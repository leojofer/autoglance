import { Glow, Wordmark } from "@/components/brand";
import { UrlForm } from "@/components/url-form";

export default function Home() {
  return (
    <main className="relative flex min-h-dvh flex-col justify-center overflow-clip px-12">
      <Glow />
      <Wordmark />
      <UrlForm />
    </main>
  );
}
