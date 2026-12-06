"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";

/** The sequence lives on the event stream and session storage, so it renders only in the browser. */
const Analysis = dynamic(() => import("@/components/analysis/analysis"), { ssr: false });

export default function AnalysisPage() {
  const { id } = useParams<{ id: string }>();
  return <Analysis id={id} />;
}
