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

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <div className={`absolute inset-x-0 top-[200px] flex justify-center ${className}`}>
      <span className="font-display text-[56px] leading-[60px] font-ultrabold tracking-[-0.03em] text-on-background">
        autoglance
      </span>
    </div>
  );
}
