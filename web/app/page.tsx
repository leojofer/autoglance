import { NightGlow, Wordmark } from "@/components/brand";
import { UrlForm } from "@/components/url-form";

/**
 * The start screen sits in the dark. Once a page is submitted the form marks
 * itself `data-leaving` and the screen turns to day: the background goes white,
 * the light fades and the wordmark takes the brand colour, so the analysis page
 * opens on the same frame instead of flashing from black to white.
 */
export default function Home() {
  return (
    <main
      data-night
      className="group/start relative flex min-h-dvh flex-col justify-center overflow-clip bg-night px-12 text-on-night transition-colors duration-700 ease-[cubic-bezier(0.65,0,0.35,1)] selection:bg-on-background selection:text-on-night has-[[data-leaving]]:bg-background"
    >
      <NightGlow className="transition-opacity duration-700 ease-out group-has-[[data-leaving]]/start:opacity-0" />
      <Wordmark tone="text-on-night transition-colors duration-700 ease-[cubic-bezier(0.65,0,0.35,1)] group-has-[[data-leaving]]/start:text-on-background" />
      <UrlForm />
    </main>
  );
}
