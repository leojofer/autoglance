"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type CSSProperties, type FormEvent } from "react";
import { parseTargetUrl } from "@/lib/target-url";

export function UrlForm() {
  const router = useRouter();
  const [value, setValue] = useState(PREFIX);
  const [message, setMessage] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [burst, setBurst] = useState<number | null>(null);
  const input = useRef<HTMLInputElement>(null);

  // The browser can autofocus the field before hydration, with the caret before the prefix.
  useEffect(() => {
    const field = input.current;
    if (field && document.activeElement === field) field.setSelectionRange(field.value.length, field.value.length);
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const target = parseTargetUrl(value);
    if (!target.ok) return setMessage(target.message);
    setPending(true);
    // The button's circle swells far enough to cover the window from wherever it sits.
    const button = (event.currentTarget as HTMLFormElement).querySelector("button")!.getBoundingClientRect();
    setBurst((2 * Math.hypot(window.innerWidth, window.innerHeight)) / button.width + 2);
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
    setBurst(null);
    setMessage(body?.error ?? "Something went wrong on our side. Please try again.");
  }

  return (
    <form
      onSubmit={submit}
      noValidate
      data-leaving={pending || undefined}
      className="landing-bar relative w-full max-w-[720px]"
    >
      <div className="flex h-[72px] items-center justify-between gap-md rounded-[36px] bg-on-night/[0.06] py-xs pr-xs pl-md shadow-[inset_0_0_0_1px_rgb(244_238_238/0.12),0_24px_80px_#E4F22233] backdrop-blur-md transition-shadow duration-300 focus-within:shadow-[inset_0_0_0_1px_rgb(244_238_238/0.28),0_24px_80px_#E4F22259]">
        <input
          ref={input}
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
          className="relative flex size-action shrink-0 items-center justify-center rounded-[28px] transition-transform duration-200 hover:scale-[1.04] active:scale-[0.97] motion-reduce:transform-none"
        >
          {/* The button's circle: on submit it swells until the whole window is white. */}
          <span
            aria-hidden
            className={`absolute inset-0 rounded-full bg-on-night ${burst ? "landing-burst" : ""}`}
            style={burst ? ({ "--burst": burst } as CSSProperties) : undefined}
          />
          <svg viewBox="0 0 24 24" className={`relative size-[22px] ${burst ? "landing-arrow-shoot" : ""}`} aria-hidden>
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
/** How long the button's burst takes to cover the window before the analysis page takes over. */
const LEAVE_MS = 1100;

/** Pasting a full URL after the prefilled "https://" would double the scheme. */
function withoutDoubledScheme(value: string): string {
  return value.replace(/^https?:\/\/(?=https?:\/\/)/i, "");
}
