import React from "react";

const GRADE_STYLES: Record<string, string> = {
  A: "bg-[#27865B]/12 text-[#27865B] border-[#27865B]/30",
  B: "bg-[#27865B]/10 text-[#27865B] border-[#27865B]/25",
  C: "bg-[#E6A23C]/15 text-[#B57514] dark:text-[#E6A23C] border-[#E6A23C]/35",
  D: "bg-[#C66A32]/15 text-[#C66A32] border-[#C66A32]/35",
  E: "bg-[#D94B43]/12 text-[#D94B43] border-[#D94B43]/30",
};

const GRADE_TITLES: Record<string, string> = {
  A: "Intact",
  B: "Stable",
  C: "Drift",
  D: "Weak",
  E: "Dead",
};

export const GradeBadge: React.FC<{ grade?: string | null; showLabel?: boolean }> = ({
  grade,
  showLabel = false,
}) => {
  if (!grade) {
    return (
      <span className="inline-flex items-center px-2.5 py-0.5 text-[11px] font-semibold rounded-full border border-[var(--border-subtle)] bg-[var(--bg-subtle)] text-[var(--text-muted)]">
        UNSCORED
      </span>
    );
  }
  const style = GRADE_STYLES[grade] || "border-[var(--border-subtle)] bg-[var(--bg-subtle)] text-[var(--text-muted)]";
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 text-[11px] font-semibold rounded-full border ${style}`}>
      {grade}
      {showLabel ? ` · ${GRADE_TITLES[grade] || ""}` : ""}
    </span>
  );
};

export const RegimeBadge: React.FC<{ regime?: string | null }> = ({ regime }) => {
  if (!regime) return <span className="text-xs text-[var(--text-muted)]">N/A</span>;
  const cls =
    regime === "STABLE"
      ? "bg-[#27865B]/12 text-[#27865B] border-[#27865B]/30"
      : regime === "TRANSITION"
      ? "bg-[#E6A23C]/15 text-[#B57514] dark:text-[#E6A23C] border-[#E6A23C]/35"
      : "bg-[#D94B43]/12 text-[#D94B43] border-[#D94B43]/30";
  const label = regime === "STABLE" ? "Low-Vol (Stable)" : regime === "TRANSITION" ? "Transition" : "High Volatility";
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 text-[11px] font-semibold rounded-full border ${cls}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {label}
    </span>
  );
};

export const SeverityBadge: React.FC<{ severity: string }> = ({ severity }) => {
  const cls =
    severity === "CRITICAL"
      ? "bg-[#D94B43]/15 text-[#D94B43] border-[#D94B43]/35"
      : severity === "HIGH"
      ? "bg-[#C66A32]/15 text-[#C66A32] border-[#C66A32]/35"
      : severity === "MEDIUM"
      ? "bg-[#E6A23C]/15 text-[#B57514] dark:text-[#E6A23C] border-[#E6A23C]/35"
      : "bg-[#75452F]/10 text-[#75452F] dark:text-[#E9A36B] border-[#75452F]/25";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide rounded-full border ${cls}`}>
      {severity}
    </span>
  );
};

export const SyntheticTag: React.FC<{ isSynthetic?: boolean }> = ({ isSynthetic }) => {
  if (!isSynthetic) return null;
  return (
    <span
      title="Synthetic demonstration dataset — not real live market data"
      className="inline-flex items-center px-2 py-0.5 text-[10px] font-semibold uppercase rounded-full border border-[#E9A36B]/50 bg-[#E9A36B]/15 text-[#75452F] dark:text-[#E9A36B]"
    >
      SYNTHETIC
    </span>
  );
};
