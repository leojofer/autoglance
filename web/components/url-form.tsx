"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { parseTargetUrl } from "@/lib/target-url";

export function UrlForm() {
  const router = useRouter();
  const [value, setValue] = useState(PREFIX);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const target = parseTargetUrl(value);
    if (!target.ok) return setMessage(target.message);
    setPending(true);
    // While the start screen turns to day, warm the analysis page's code and start the job.
    void import("@/components/analysis/analysis").catch(() => {});
    const [response] = await Promise.all([
      fetch("/api/jobs", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ url: target.url }),
      }).catch(() => null),
      new Promise((resolve) => setTimeout(resolve, LEAVE_MS)),
    ]);
    const body = (await response?.json().catch(() => null)) as { id?: string; error?: string } | null;
    if (response?.ok && body?.id) return router.push(`/a/${body.id}`);
    setPending(false);
    setMessage(body?.error ?? "Something went wrong on our side. Please try again.");
  }

  return (
    <form
      onSubmit={submit}
      noValidate
      data-leaving={pending || undefined}
      className="relative w-full max-w-[720px] self-center transition-opacity duration-500 ease-out data-leaving:opacity-0"
    >
      <div className="flex h-[72px] items-center justify-between gap-md rounded-[36px] bg-on-night/[0.06] py-xs pr-xs pl-md shadow-[inset_0_0_0_1px_rgb(244_238_238/0.12),0_24px_80px_#E4F22233] backdrop-blur-md transition-shadow duration-300 focus-within:shadow-[inset_0_0_0_1px_rgb(244_238_238/0.28),0_24px_80px_#E4F22259]">
        <input
          autoFocus
          type="url"
          inputMode="url"
          autoComplete="url"
          spellCheck={false}
          aria-label="Sales page address"
          aria-invalid={message !== null}
          aria-describedby={message ? "url-message" : undefined}
          value={value}
          onFocus={(e) => e.currentTarget.setSelectionRange(value.length, value.length)}
          onChange={(e) => {
            setValue(withoutDoubledScheme(e.target.value));
            setMessage(null);
          }}
          className="min-w-0 flex-1 bg-transparent font-display text-[24px] leading-[28px] font-light tracking-normal text-on-night caret-on-night outline-none placeholder:text-on-night/35"
        />
        <button
          type="submit"
          disabled={pending}
          aria-label="Analyse page"
          className="flex size-action shrink-0 items-center justify-center rounded-[28px] bg-on-night transition-[opacity,transform] duration-200 hover:scale-[1.04] active:scale-[0.97] disabled:opacity-45 motion-reduce:transform-none"
        >
          <svg viewBox="0 0 24 24" className="size-[22px]" aria-hidden>
            <path
              d="M5 12h14M13 6l6 6-6 6"
              fill="none"
              stroke="var(--color-night)"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </div>
      {message && (
        <p
          id="url-message"
          role="alert"
          className="absolute inset-x-0 top-full mt-sm text-center font-body text-base leading-base font-light text-on-night/70"
        >
          {message}
        </p>
      )}
    </form>
  );
}

const PREFIX = "https://";
/** How long the start screen takes to turn to day before the analysis page takes over. */
const LEAVE_MS = 700;

/** Pasting a full URL after the prefilled "https://" would double the scheme. */
function withoutDoubledScheme(value: string): string {
  return value.replace(/^https?:\/\/(?=https?:\/\/)/i, "");
}
