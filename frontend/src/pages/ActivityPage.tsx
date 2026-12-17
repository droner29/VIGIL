import React, { useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldCheck } from "lucide-react";
import { v2Request } from "../api/client";
import { EmptyState, KpiCard, SkeletonBlock } from "../components/ui/VigilUI";

export const ActivityPage: React.FC = () => {
  const [events, setEvents] = useState<any[]>([]);
  const [impact, setImpact] = useState<any>(null);
  const [category, setCategory] = useState("ALL");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [aud, imp] = await Promise.all([
        v2Request(`/audit?category=${category}&limit=100`),
        v2Request("/business-impact"),
      ]);
      setEvents(aud.events || []);
      setImpact(imp);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [category]);

  const m = impact?.measured_product_usage || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-[var(--text-heading)] flex items-center gap-2">
            <Activity className="h-6 w-6 text-[#C66A32]" /> Activity, Audit &amp; Business Impact
          </h1>
          <p className="text-sm text-[var(--text-muted)]">
            Every sync, risk preview, dry-run check, and live bracket submission is immutably logged and separated between simulation and real exchange execution.
          </p>
        </div>
        <button onClick={load} className="btn-secondary text-xs flex items-center gap-1.5 self-start">
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {/* Business Impact Measured Metrics */}
      {impact && (
        <div className="panel-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-bold text-[var(--text-heading)] flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-[#27865B]" /> Measured Delta Value Indicators
            </h2>
            <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded bg-[#27865B]/12 text-[#27865B]">
              100% Measured DB Counts (Zero Fabricated Revenue Projections)
            </span>
          </div>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <KpiCard label="Verified Connections" value={m.verified_connections ?? 0} tone="brand" />
            <KpiCard label="Fills Ingested (/v2/fills)" value={m.fills_ingested ?? 0} tone="default" />
            <KpiCard label="Protection Previews" value={m.protection_previews_computed ?? 0} tone="warning" />
            <KpiCard
              label="Protected Positions Share"
              value={`${m.bracket_coverage_pct ?? 0}%`}
              subtext={`${m.latest_protected_positions ?? 0} of ${m.latest_open_positions ?? 0} open`}
              tone="healthy"
            />
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap gap-1.5">
        {["ALL", "CONNECTION", "SYNC", "PREVIEW", "BRACKET", "SECURITY", "ERROR"].map((c) => (
          <button
            key={c}
            onClick={() => setCategory(c)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
              category === c
                ? "bg-[#C66A32] text-white"
                : "bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            }`}
          >
            {c}
          </button>
        ))}
      </div>

      {/* Chronological Timeline */}
      <div className="panel-card p-5">
        {loading ? (
          <SkeletonBlock lines={5} />
        ) : events.length === 0 ? (
          <EmptyState
            title="No activity recorded yet"
            description="Connect your Delta account, sync fills, or preview a bracket order to populate the audit timeline."
          />
        ) : (
          <div className="space-y-3">
            {events.map((ev) => (
              <div
                key={ev.id}
                className="p-3.5 rounded-xl subtle-surface border border-[var(--border-subtle)] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-[var(--bg-hover)] text-[var(--text-heading)]">
                      {ev.category}
                    </span>
                    <span
                      className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded ${
                        ev.is_simulation
                          ? "bg-[#E6A23C]/15 text-[#9B6615] dark:text-[#E9A36B]"
                          : "bg-[#27865B]/15 text-[#27865B]"
                      }`}
                    >
                      {ev.is_simulation ? "SIMULATION / DRY-RUN" : "ACTUAL EXCHANGE / VAULT"}
                    </span>
                    <span className="font-semibold text-sm text-[var(--text-primary)]">{ev.summary}</span>
                  </div>
                  <div className="text-[11px] font-mono text-[var(--text-muted)]">
                    {ev.event_type} · Corr: {ev.correlation_id?.slice(0, 8)}
                  </div>
                </div>
                <div className="text-xs text-[var(--text-muted)] whitespace-nowrap">
                  {new Date(ev.created_at).toLocaleString()}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

