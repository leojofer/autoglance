import Link from "next/link";
import { Glow, Wordmark } from "@/components/brand";
import type { JobError } from "@/lib/schema.gen";

const MESSAGES: Record<JobError["code"], string> = {
  unreachable: "We couldn’t reach that page. Check the address and try again.",
  blocked: "That site turned our visit away, so we couldn’t read the page.",
  login_wall: "That page is behind a login. autoglance can only read public pages.",
  timeout: "That page took too long to load. Try again in a moment.",
  internal: "Something went wrong on our side. Please try again.",
};

export function ErrorState({ code }: { code: JobError["code"] }) {
  return (
    <main className="relative flex min-h-dvh flex-col items-center justify-center gap-md overflow-clip px-12 text-center">
      <Glow />
      <Wordmark />
      <p role="alert" className="relative max-w-[560px] font-body text-[24px] leading-[32px] font-light tracking-normal text-foreground">
        {MESSAGES[code]}
      </p>
      <Link
        href="/"
        className="relative flex h-action items-center rounded-[28px] bg-primary px-md font-body text-base leading-base text-on-primary"
      >
        Try another page
      </Link>
    </main>
  );
}
