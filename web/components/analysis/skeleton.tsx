import type { LayoutBlock, PageLayout } from "@/lib/schema.gen";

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

/** Grey blocks shaped like this page's fold. Fills a `container-type: size` box of the viewport's aspect. */
export function Skeleton({ layout, pulse = false }: { layout: PageLayout; pulse?: boolean }) {
  const { w, h } = layout.viewport;
  const px = (value: number) => `calc(${value} * 100cqw / ${w})`;
  return (
    <div className={`absolute inset-0 ${pulse ? "animate-breathe" : "animate-fade-in"}`} aria-hidden>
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
  );
}
