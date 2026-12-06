import { NightGlow } from "@/components/brand";
import { UrlForm } from "@/components/url-form";

/**
 * The start screen, as the demo opens it: the screen spins in behind a dark disc that
 * glides off like an eclipse ending, then the wordmark and the bar glide in as one block.
 * On submit the button swells until the whole window is white (see UrlForm), and the
 * analysis page opens on that white frame.
 */
export default function Home() {
  return (
    <main
      data-night
      className="relative min-h-dvh overflow-clip bg-night px-12 text-on-night selection:bg-on-background selection:text-on-night"
    >
      <div className="landing-spin absolute inset-0">
        <NightGlow />
      </div>
      <div className="relative flex min-h-dvh flex-col items-center justify-center gap-[100px]">
        <h1 className="landing-wordmark font-display text-[56px] leading-[60px] font-ultrabold tracking-[-0.03em]">autoglance</h1>
        <UrlForm />
      </div>
      <div aria-hidden className="landing-eclipse pointer-events-none fixed top-1/2 left-1/2 rounded-full bg-night" />
    </main>
  );
}
