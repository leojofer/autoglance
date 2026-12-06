"use client";

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { agentPrompt } from "@/lib/analysis/agent-prompt";
import { money, percent, points, relativeChange } from "@/lib/analysis/format";
import type { PageImproved, Results as ResultsEvent } from "@/lib/schema.gen";
import { BeforeAfter, FullPage, reducedMotion } from "./before-after";
import { ChangePins, Changes, useChanges, usePageTree } from "./changes";
import { Monitor } from "./monitor";
import { ARTBOARD } from "./stage";
import { VERSION_CARDS } from "./versions";

const BAR_MAX = 160;
const PILL =
  "flex h-[40px] items-center rounded-[20px] bg-background px-sm font-body text-sm leading-sm text-foreground shadow-[0_0_0_1px_rgb(17_17_17/0.12),0_8px_24px_rgb(17_17_17/0.12)]";
const COUNT_MS = 1400;
const COPIED_MS = 2400;
/** The placeholder bars' lengths before the numbers arrive, as a share of BAR_MAX. */
const PLACEHOLDER_BARS = [0.8, 0.55];

/** The monitor whose screen is the winning version's card on the versions scene, in artboard px. */
function fromCard(version: number | null | undefined) {
  const card = VERSION_CARDS[version ?? 0] ?? VERSION_CARDS[0];
  const width = (card.width * 996) / 960;
  const bezel = (18 * width) / 996;
  return { left: card.left - bezel, top: card.top - bezel, width };
}

/**
 * The transform that puts `monitor` where the versions scene drew the winning card, in a
 * 1440×900 artboard scaled to fit `scene` (as Stage does).
 */
function fromVersion(scene: DOMRect, monitor: DOMRect, version: number | null | undefined): string {
  const box = fromCard(version);
  const scale = Math.min(scene.width / ARTBOARD.w, scene.height / ARTBOARD.h);
  const x = scene.left + scene.width / 2 + (box.left - ARTBOARD.w / 2) * scale;
  const y = scene.top + scene.height / 2 + (box.top - ARTBOARD.h / 2) * scale;
  return `translate(${x - monitor.left}px, ${y - monitor.top}px) scale(${(box.width * scale) / monitor.width})`;
}

/**
 * The final screen (Paper's 08 and 09 in one, without 09's Week 1–8 chart,
 * see ARCHITECTURE.md): the before/after slider in a monitor, grown out of
 * 07's merged monitor, beside conversion rate big, then revenue per visitor
 * (hidden when there's no price) and bounce rate with before/after bars.
 * Until `results` arrives the metrics hold their place with a placeholder.
 * Under the metrics, every change as a plain card, each pinned on the
 * screenshot when it sits on the fold.
 */
export function Results({
  before,
  tree,
  improved,
  results,
  hasPrice,
  tested,
}: {
  before: string;
  /** The captured page tree's URL, for the text each change replaces. */
  tree: string | null;
  improved: PageImproved;
  results: ResultsEvent | null;
  /** Whether the page shows a price, so the revenue slot is kept before `results` says. */
  hasPrice: boolean;
  /** How many versions the crowd tried before this one won. */
  tested: number;
}) {
  const scene = useRef<HTMLElement>(null);
  const monitor = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  const pageTree = usePageTree(tree);
  const changes = useChanges(improved, pageTree);
  const [active, setActive] = useState<string | null>(null);
  const list = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    // Measured before the first paint, then the monitor flies in from the winning version's card.
    const element = monitor.current!;
    element.style.setProperty(
      "--from",
      fromVersion(scene.current!.getBoundingClientRect(), element.getBoundingClientRect(), improved.version),
    );
    element.classList.add("motion-safe:animate-from-merged");
    // Once, on entry: the version never changes on this screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <main ref={scene} className="h-dvh w-full overflow-y-auto bg-background">
      <div className="flex w-full flex-col items-center px-sm tablet:px-[80px]">
        <div className={`flex min-h-dvh w-full max-w-[1280px] flex-col items-center justify-center gap-md py-md lg:flex-row lg:justify-between lg:gap-gutter ${changes.length > 0 ? "lg:items-start" : ""}`}>
          {/* On wide screens the monitor stays in view beside a long list of changes, so a change's pin is always on screen. */}
          <div className="flex w-full max-w-[664px] shrink-0 flex-col items-center gap-sm lg:sticky lg:top-md">
            <div ref={monitor} className="w-full origin-top-left">
              <Monitor className="w-full">
                <BeforeAfter before={before} after={improved.fold} />
                <ChangePins changes={changes} active={active} />
              </Monitor>
            </div>
            <div className="flex flex-col items-center gap-xs motion-safe:animate-panel-in">
              <div className="flex flex-wrap justify-center gap-xs">
                {changes.length > 0 && (
                  <CopyPrompt
                    text={() =>
                      agentPrompt({
                        url: pageTree?.meta.final_url ?? null,
                        changes,
                        tested,
                        conversion: results && {
                          before: results.before.conversion_rate,
                          after: results.after.conversion_rate,
                        },
                      })
                    }
                  />
                )}
                <button type="button" onClick={() => setFull(true)} className={PILL}>
                  Open full page
                </button>
                {changes.length > 0 && (
                  <button
                    type="button"
                    onClick={() => list.current?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth" })}
                    className={`${PILL} lg:hidden`}
                  >
                    See {changes.length} {changes.length === 1 ? "change" : "changes"} ↓
                  </button>
                )}
              </div>
              {improved.ops.length === 0 && (
                <p className="text-center font-body text-sm leading-sm text-subtle">
                  No changes proposed: this page already does what the crowd needed.
                </p>
              )}
            </div>
          </div>
          <div className="flex w-full max-w-[544px] min-w-0 flex-col gap-[56px] lg:basis-0 lg:grow">
            <Metrics results={results} hasPrice={hasPrice} />
            {changes.length > 0 && (
              <div ref={list} className="scroll-mt-md">
                <Changes changes={changes} active={active} onActive={setActive} />
              </div>
            )}
          </div>
        </div>
      </div>
      {full && <FullPage src={improved.full} onClose={() => setFull(false)} />}
    </main>
  );
}

/** Copies the prompt for a coding agent; says so for a moment, or says it couldn't. */
function CopyPrompt({ text }: { text: () => string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (state === "idle") return;
    const timer = setTimeout(() => setState("idle"), COPIED_MS);
    return () => clearTimeout(timer);
  }, [state]);

  return (
    <button
      type="button"
      onClick={() =>
        navigator.clipboard.writeText(text()).then(
          () => setState("copied"),
          () => setState("failed"),
        )
      }
      className="flex h-[40px] items-center gap-[8px] rounded-[20px] bg-foreground px-sm font-body text-sm leading-sm text-on-primary shadow-[0_8px_24px_rgb(17_17_17/0.18)] transition-transform duration-200 hover:scale-[1.03] active:scale-[0.98] motion-reduce:transform-none"
    >
      <span aria-hidden className="size-[8px] rounded-full bg-glow" />
      <span aria-live="polite">
        {state === "copied" ? "Copied. Paste it into your agent" : state === "failed" ? "Couldn't copy" : "Copy prompt for agent to apply"}
      </span>
    </button>
  );
}

function Metrics({ results, hasPrice }: { results: ResultsEvent | null; hasPrice: boolean }) {
  const revenue = results ? revenueOf(results) : hasPrice ? null : undefined;

  return (
    <div
      aria-busy={!results}
      className="flex w-full min-w-0 flex-col gap-[40px] motion-safe:animate-stats-in"
    >
      <div className="flex flex-col gap-[6px]">
        <Label>Conversion rate</Label>
        <div className="flex flex-wrap items-center gap-sm">
          <span className="font-display text-[56px] leading-[60px] font-ultrabold tracking-hero text-foreground tablet:text-display tablet:leading-[84px]">
            {results ? <CountUp value={results.after.conversion_rate} format={percent} /> : <Pending />}
          </span>
          {results && (
            <span className="flex h-[36px] items-center rounded-[18px] bg-on-background px-[14px] font-display text-[16px] leading-[20px] font-ultrabold text-on-primary motion-safe:animate-fade-in">
              {relativeChange(results.before.conversion_rate, results.delta.conversion_rate)}
            </span>
          )}
        </div>
        {results ? (
          <Label>
            {results.delta.conversion_rate > 0 ? "up from" : results.delta.conversion_rate < 0 ? "down from" : "same as"}{" "}
            {percent(results.before.conversion_rate)} before autoglance
          </Label>
        ) : (
          <div role="status" className="font-body text-[15px] leading-[18px] text-subtle motion-safe:animate-breathe">
            Testing the new version on the same visitors…
          </div>
        )}
      </div>
      <div className="flex flex-col gap-[40px] tablet:flex-row">
        {revenue !== undefined && (
          <Secondary
            label="Revenue per visitor"
            data={
              revenue && {
                value: revenue.after,
                format: money,
                change: relativeChange(revenue.before, revenue.delta),
                beforeText: `${money(revenue.before)} before`,
                before: revenue.before,
              }
            }
          />
        )}
        <Secondary
          label="Bounce rate"
          data={
            results && {
              value: results.after.bounce_rate,
              format: (rate) => percent(rate, 0),
              change: points(results.delta.bounce_rate),
              beforeText: `${percent(results.before.bounce_rate, 0)} before`,
              before: results.before.bounce_rate,
            }
          }
        />
      </div>
    </div>
  );
}

/** Revenue per visitor before and after, or undefined when the page has no price. */
function revenueOf({ before, after, delta }: ResultsEvent) {
  return before.revenue_per_visitor !== null && after.revenue_per_visitor !== null && delta.revenue_per_visitor !== null
    ? { before: before.revenue_per_visitor, after: after.revenue_per_visitor, delta: delta.revenue_per_visitor }
    : undefined;
}

function Label({ children }: { children: ReactNode }) {
  return <div className="font-body text-[15px] leading-[18px] text-subtle">{children}</div>;
}

/** A metric's slot before its number arrives: same line box, quiet. */
function Pending() {
  return (
    <span aria-label="Not measured yet" className="text-muted motion-safe:animate-breathe">
      —
    </span>
  );
}

/** Counts from 0 up to `value` once, easing out; shows `value` at once under reduced motion. */
function CountUp({ value, format }: { value: number; format: (value: number) => string }) {
  const [shown, setShown] = useState(() => (reducedMotion() ? value : 0));

  useEffect(() => {
    if (reducedMotion()) return;
    const start = performance.now();
    let id = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / COUNT_MS);
      setShown(value * (1 - (1 - t) ** 3));
      if (t < 1) id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [value]);

  return (
    <>
      <span aria-hidden className="tabular-nums">
        {format(shown)}
      </span>
      <span className="sr-only">{format(value)}</span>
    </>
  );
}

function Secondary({
  label,
  data,
}: {
  label: string;
  data: {
    value: number;
    format: (value: number) => string;
    change: string;
    beforeText: string;
    before: number;
  } | null;
}) {
  const scale = data ? BAR_MAX / Math.max(data.before, data.value, Number.EPSILON) : BAR_MAX;
  return (
    <div className="flex basis-0 flex-col gap-[14px] tablet:grow">
      <Label>{label}</Label>
      <div className="flex items-baseline gap-[10px]">
        <span className="font-display text-xl leading-xl font-ultrabold tracking-[-0.03em] text-foreground">
          {data ? <CountUp value={data.value} format={data.format} /> : <Pending />}
        </span>
        {data && (
          <span className="font-display text-[15px] leading-[18px] font-ultrabold text-on-background motion-safe:animate-fade-in">
            {data.change}
          </span>
        )}
      </div>
      {data ? (
        <div key="bars" className="flex flex-col gap-[6px]" aria-hidden>
          <Bar width={data.before * scale} color="bg-[#D6D1D1]" text={data.beforeText} textColor="text-subtle" />
          <Bar width={data.value * scale} color="bg-on-background" text="after" textColor="text-foreground" />
        </div>
      ) : (
        <div key="placeholder" className="flex flex-col gap-[6px] motion-safe:animate-breathe" aria-hidden>
          <Bar width={PLACEHOLDER_BARS[0] * BAR_MAX} color="bg-surface" text="before" textColor="text-muted" still />
          <Bar width={PLACEHOLDER_BARS[1] * BAR_MAX} color="bg-surface" text="after" textColor="text-muted" still />
        </div>
      )}
    </div>
  );
}

function Bar({
  width,
  color,
  text,
  textColor,
  still = false,
}: {
  width: number;
  color: string;
  text: string;
  textColor: string;
  still?: boolean;
}) {
  return (
    <div className="flex items-center gap-[10px]">
      <div
        className={`h-[10px] shrink-0 rounded-r-[4px] ${still ? "" : "motion-safe:animate-bar-in"} ${color}`}
        style={{ width }}
      />
      <span className={`shrink-0 font-body text-[12px] leading-[16px] whitespace-pre ${textColor}`}>{text}</span>
    </div>
  );
}
