"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { Wordmark } from "@/components/brand";

/**
 * The sequence lives on the event stream and session storage, so it renders only in the browser.
 * While its code loads, the wordmark holds the frame the start screen handed over.
 */
const Analysis = dynamic(() => import("@/components/analysis/analysis"), {
  ssr: false,
  loading: () => <Wordmark className="animate-breathe" />,
});

export default function AnalysisPage() {
  const { id } = useParams<{ id: string }>();
  return <Analysis id={id} />;
}
