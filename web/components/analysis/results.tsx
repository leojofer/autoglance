import { money, percent, points, relativeChange } from "@/lib/analysis/format";
import type { Results as ResultsEvent } from "@/lib/schema.gen";
import { Monitor, Screenshot } from "./monitor";

const BAR_MAX = 160;

/**
 * Paper's 09 without the Week 1–8 chart (see ARCHITECTURE.md): the improved
 * page in a monitor, conversion rate big, then revenue per visitor (hidden
 * when there's no price) and bounce rate with before/after bars.
 */
export function Results({ results, fold }: { results: ResultsEvent; fold: string }) {
  const { before, after, delta } = results;
  const revenue =
    before.revenue_per_visitor !== null && after.revenue_per_visitor !== null && delta.revenue_per_visitor !== null
      ? { before: before.revenue_per_visitor, after: after.revenue_per_visitor, delta: delta.revenue_per_visitor }
      : null;

  return (
    <main className="flex min-h-dvh w-full items-center justify-center bg-background px-sm py-md tablet:px-[80px]">
      <div className="flex w-full max-w-[1280px] flex-col items-center gap-md lg:flex-row lg:justify-between lg:gap-gutter">
        <Monitor className="w-full max-w-[664px] shrink-0 motion-safe:animate-settle-in">
          <Screenshot src={fold} />
        </Monitor>
        <div className="flex w-full max-w-[544px] min-w-0 flex-col gap-[40px] motion-safe:animate-stats-in lg:basis-0 lg:grow">
          <div className="flex flex-col gap-[6px]">
            <Label>Conversion rate</Label>
            <div className="flex flex-wrap items-center gap-sm">
              <span className="font-display text-[56px] leading-[60px] font-ultrabold tracking-hero text-foreground tablet:text-display tablet:leading-[84px]">
                {percent(after.conversion_rate)}
              </span>
              <span className="flex h-[36px] items-center rounded-[18px] bg-on-background px-[14px] font-display text-[16px] leading-[20px] font-ultrabold text-on-primary">
                {relativeChange(before.conversion_rate, delta.conversion_rate)}
              </span>
            </div>
            <Label>
              {delta.conversion_rate > 0 ? "up from" : delta.conversion_rate < 0 ? "down from" : "same as"}{" "}
              {percent(before.conversion_rate)} before autoglance
            </Label>
          </div>
          <div className="flex flex-col gap-[40px] tablet:flex-row">
            {revenue && (
              <Secondary
                label="Revenue per visitor"
                value={money(revenue.after)}
                change={relativeChange(revenue.before, revenue.delta)}
                beforeText={`${money(revenue.before)} before`}
                before={revenue.before}
                after={revenue.after}
              />
            )}
            <Secondary
              label="Bounce rate"
              value={percent(after.bounce_rate, 0)}
              change={points(delta.bounce_rate)}
              beforeText={`${percent(before.bounce_rate, 0)} before`}
              before={before.bounce_rate}
              after={after.bounce_rate}
            />
          </div>
        </div>
      </div>
    </main>
  );
}

function Label({ children }: { children: React.ReactNode }) {
  return <div className="font-body text-[15px] leading-[18px] text-subtle">{children}</div>;
}

function Secondary(props: {
  label: string;
  value: string;
  change: string;
  beforeText: string;
  before: number;
  after: number;
}) {
  const scale = BAR_MAX / Math.max(props.before, props.after, Number.EPSILON);
  return (
    <div className="flex basis-0 flex-col gap-[14px] tablet:grow">
      <Label>{props.label}</Label>
      <div className="flex items-baseline gap-[10px]">
        <span className="font-display text-xl leading-xl font-ultrabold tracking-[-0.03em] text-foreground">
          {props.value}
        </span>
        <span className="font-display text-[15px] leading-[18px] font-ultrabold text-on-background">
          {props.change}
        </span>
      </div>
      <div className="flex flex-col gap-[6px]" aria-hidden>
        <Bar width={props.before * scale} color="bg-[#D6D1D1]" text={props.beforeText} textColor="text-subtle" />
        <Bar width={props.after * scale} color="bg-on-background" text="after" textColor="text-foreground" />
      </div>
    </div>
  );
}

function Bar({ width, color, text, textColor }: { width: number; color: string; text: string; textColor: string }) {
  return (
    <div className="flex items-center gap-[10px]">
      <div className={`h-[10px] shrink-0 rounded-r-[4px] motion-safe:animate-bar-in ${color}`} style={{ width }} />
      <span className={`shrink-0 font-body text-[12px] leading-[16px] whitespace-pre ${textColor}`}>{text}</span>
    </div>
  );
}
