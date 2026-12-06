const GLOWS = [
  { corner: "-left-[380px] -top-[340px]", opacity: 0.16 },
  { corner: "-right-[380px] -top-[340px]", opacity: 0.12 },
  { corner: "-left-[380px] -bottom-[340px]", opacity: 0.12 },
  { corner: "-right-[380px] -bottom-[340px]", opacity: 0.16 },
];

/** The faint burgundy light in each corner of the page. */
export function Glow() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 overflow-clip">
      {GLOWS.map(({ corner, opacity }) => (
        <div
          key={corner}
          className={`absolute ${corner} h-[620px] w-[760px] rounded-full bg-on-background blur-[160px]`}
          style={{ opacity }}
        />
      ))}
    </div>
  );
}

/**
 * The light on the dark start screen: the brand burgundy rising from below
 * the wordmark, and a softer pool in the two lower corners. Plain gradients,
 * no blur filter, and nothing moves. Pass `className` to fade it out.
 */
export function NightGlow({ className = "" }: { className?: string }) {
  return (
    <div aria-hidden className={`pointer-events-none fixed inset-0 overflow-clip ${className}`}>
      <Light className="top-[-420px] left-1/2 h-[900px] w-[1500px] -translate-x-1/2" strength={55} />
      <Light className="-bottom-[420px] left-1/2 h-[760px] w-[1300px] -translate-x-1/2" strength={70} />
      <Light className="-bottom-[360px] -left-[420px] h-[700px] w-[900px]" strength={45} />
      <Light className="-right-[420px] -bottom-[360px] h-[700px] w-[900px]" strength={45} />
    </div>
  );
}

function Light({ className, strength }: { className: string; strength: number }) {
  return (
    <div
      className={`absolute rounded-full ${className}`}
      style={{
        backgroundImage: `radial-gradient(closest-side, color-mix(in srgb, var(--color-on-background) ${strength}%, transparent), transparent)`,
      }}
    />
  );
}

/** `tone` sets the colour, so the start screen can show it light on dark. */
export function Wordmark({ className = "", tone = "text-on-background" }: { className?: string; tone?: string }) {
  return (
    <div className={`absolute inset-x-0 top-[200px] flex justify-center ${className}`}>
      <span className={`font-display text-[56px] leading-[60px] font-ultrabold tracking-[-0.03em] ${tone}`}>
        autoglance
      </span>
    </div>
  );
}
