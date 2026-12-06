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
    const response = await fetch("/api/jobs", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: target.url }),
    }).catch(() => null);
    const body = (await response?.json().catch(() => null)) as { id?: string; error?: string } | null;
    if (response?.ok && body?.id) return router.push(`/a/${body.id}`);
    setPending(false);
    setMessage(body?.error ?? "Something went wrong on our side. Please try again.");
  }

  return (
    <form onSubmit={submit} noValidate className="relative w-full max-w-[720px] self-center">
      <div className="flex h-[72px] items-center justify-between gap-md rounded-[36px] bg-field py-xs pr-xs pl-md shadow-[0_1px_2px_#5E0B160F,0_12px_40px_#5E0B161A]">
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
          className="min-w-0 flex-1 bg-transparent font-display text-[24px] leading-[28px] font-light tracking-normal caret-foreground outline-none placeholder:text-foreground/35"
        />
        <button
          type="submit"
          disabled={pending}
          aria-label="Analyse page"
          className="flex size-action shrink-0 items-center justify-center rounded-[28px] bg-primary transition-opacity disabled:opacity-45"
        >
          <svg viewBox="0 0 24 24" className="size-[22px]" aria-hidden>
            <path
              d="M5 12h14M13 6l6 6-6 6"
              fill="none"
              stroke="var(--color-on-primary)"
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
          className="absolute inset-x-0 top-full mt-sm text-center font-body text-base leading-base font-light text-on-background"
        >
          {message}
        </p>
      )}
    </form>
  );
}

const PREFIX = "https://";

/** Pasting a full URL after the prefilled "https://" would double the scheme. */
function withoutDoubledScheme(value: string): string {
  return value.replace(/^https?:\/\/(?=https?:\/\/)/i, "");
}
