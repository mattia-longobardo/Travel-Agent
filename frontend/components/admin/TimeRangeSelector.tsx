"use client";
import { Segmented } from "@/components/admin/AnalyticsChrome";

const OPTS: { value: string; label: string }[] = [
  { value: "7d", label: "7g" }, { value: "30d", label: "30g" },
  { value: "90d", label: "90g" }, { value: "all", label: "Tutto" },
];

export function TimeRangeSelector({ value, onChange }: { value: string; onChange: (r: string) => void }) {
  return <Segmented label="Periodo" options={OPTS} value={value} onChange={onChange} />;
}
