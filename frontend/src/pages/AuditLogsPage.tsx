import React, { useEffect, useState } from "react";
import { ScrollText, Search } from "lucide-react";
import { apiRequest } from "../api/client";
import { SkeletonBlock } from "../components/ui/VigilUI";

export const AuditLogsPage: React.FC = () => {
  const [logs, setLogs] = useState<any[]>([]);
  const [eventFilter, setEventFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ limit: "150" });
      if (eventFilter) params.set("event_type", eventFilter);
      const res = await apiRequest<{ items: any[] }>(`/audit?${params.toString()}`);
      setLogs(res.items || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [eventFilter]);

  const visible = logs.filter((l) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return l.event_type.toLowerCase().includes(q) || JSON.stringify(l.details).toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
            <ScrollText className="h-6 w-6 text-[#C66A32]" /> Immutable Audit Logs
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Complete trace of ingestion, model inference, health transitions, policy decisions, approvals, and autopsies
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <div className="relative">
            <Search className="h-4 w-4 text-[var(--text-muted)] absolute left-3 top-2.5" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search audit trail..."
              className="input-dark pl-9 w-56 text-xs"
            />
          </div>
          <select className="input-dark w-56 text-xs" value={eventFilter} onChange={(e) => setEventFilter(e.target.value)}>
            <option value="">All Event Types</option>
            <option value="MARKET_BAR_RECEIVED">MARKET_BAR_RECEIVED</option>
            <option value="TRADE_CLOSED">TRADE_CLOSED</option>
            <option value="MODEL_TRAINED">MODEL_TRAINED</option>
            <option value="STRATEGY_EVALUATED">STRATEGY_EVALUATED</option>
            <option value="ACTION_REQUESTED">ACTION_REQUESTED</option>
            <option value="ACTION_APPROVED">ACTION_APPROVED</option>
            <option value="ACTION_EXECUTED">ACTION_EXECUTED</option>
            <option value="AUTOPSY_GENERATED">AUTOPSY_GENERATED</option>
            <option value="REPLAY_COMPLETED">REPLAY_COMPLETED</option>
          </select>
        </div>
      </div>

      <div className="panel-card p-5 overflow-x-auto">
        {loading ? (
          <SkeletonBlock lines={5} />
        ) : visible.length === 0 ? (
          <div className="text-xs text-[var(--text-muted)] py-6 text-center">No audit events recorded.</div>
        ) : (
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-left text-[var(--text-muted)] font-sans">
                <th className="py-2.5 pr-3">Timestamp</th>
                <th className="py-2.5 pr-3">Event Type</th>
                <th className="py-2.5 pr-3">Model Ver</th>
                <th className="py-2.5 pr-3">Correlation ID</th>
                <th className="py-2.5">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {visible.map((l) => (
                <tr key={l.id} className="hover:bg-[var(--bg-hover)]/50">
                  <td className="py-2.5 pr-3 text-[var(--text-muted)] whitespace-nowrap">{l.timestamp.slice(0, 19)}Z</td>
                  <td className="py-2.5 pr-3 text-[#C66A32] font-semibold whitespace-nowrap">{l.event_type}</td>
                  <td className="py-2.5 pr-3">{l.model_version || "—"}</td>
                  <td className="py-2.5 pr-3 text-[var(--text-muted)]">{l.correlation_id?.slice(0, 8)}</td>
                  <td className="py-2.5 max-w-md truncate text-[var(--text-primary)]">{JSON.stringify(l.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
