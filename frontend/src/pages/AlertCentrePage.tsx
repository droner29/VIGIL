import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Check, CheckCircle2, ChevronDown, ChevronUp, Search, Sparkles, X } from "lucide-react";
import { apiRequest } from "../api/client";
import { SeverityBadge } from "../components/GradeBadge";
import { ConfirmDialog, EmptyState, SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const AlertCentrePage: React.FC = () => {
  const { pushToast } = useToast();
  const [alerts, setAlerts] = useState<any[]>([]);
  const [actions, setActions] = useState<any[]>([]);
  const [strategyNames, setStrategyNames] = useState<Record<string, string>>({});
  const [strategyFilter, setStrategyFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"newest" | "severity">("newest");
  const [expandedAlertId, setExpandedAlertId] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<{ id: string; kind: "approve" | "reject"; label: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (strategyFilter) params.set("strategy_id", strategyFilter);
      if (severityFilter) params.set("severity", severityFilter);
      if (categoryFilter) params.set("category", categoryFilter);
      const [al, ac, st] = await Promise.all([
        apiRequest<{ items: any[] }>(`/alerts?${params.toString()}`),
        apiRequest<{ requests: any[] }>("/actions"),
        apiRequest<{ items: any[] }>("/strategies").catch(() => ({ items: [] })),
      ]);
      const nameMap: Record<string, string> = {};
      for (const s of st.items || []) {
        nameMap[s.id] = s.name;
      }
      setStrategyNames(nameMap);
      setAlerts(al.items || []);
      setActions(ac.requests || []);
    } catch (err: any) {
      setError(err?.message || "Failed to load alerts.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [strategyFilter, severityFilter, categoryFilter]);

  const ackAlert = async (id: string) => {
    await apiRequest(`/alerts/${id}/acknowledge`, { method: "POST" });
    pushToast("Alert Acknowledged", "Marked as acknowledged.", "info");
    await load();
  };

  const resolveAlert = async (id: string) => {
    await apiRequest(`/alerts/${id}/resolve`, { method: "POST" });
    pushToast("Alert Resolved", "Risk alert resolved and logged.", "success");
    await load();
  };

  const reviewAction = async (id: string, kind: "approve" | "reject") => {
    await apiRequest(`/actions/${id}/${kind}`, {
      method: "POST",
      body: JSON.stringify({ note: `${kind} via Risk Alerts` }),
    });
    pushToast(
      kind === "approve" ? "Intervention Approved (Paper)" : "Intervention Rejected",
      "Decision persisted to immutable audit log.",
      kind === "approve" ? "success" : "info"
    );
    setConfirmAction(null);
    await load();
  };

  const visibleAlerts = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = alerts.filter((a) => {
      if (!q) return true;
      const sName = (strategyNames[a.strategy_id] || "").toLowerCase();
      return (
        a.message.toLowerCase().includes(q) ||
        a.category.toLowerCase().includes(q) ||
        sName.includes(q)
      );
    });
    const sevOrder: Record<string, number> = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };
    return [...filtered].sort((a, b) => {
      if (sortBy === "severity") {
        return (sevOrder[a.severity] ?? 9) - (sevOrder[b.severity] ?? 9);
      }
      return String(b.timestamp).localeCompare(String(a.timestamp));
    });
  }, [alerts, search, sortBy, strategyNames]);

  const visibleActions = useMemo(
    () => (strategyFilter ? actions.filter((a) => a.strategy_id === strategyFilter) : actions),
    [actions, strategyFilter]
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
          <AlertTriangle className="h-6 w-6 text-[#C66A32]" /> Risk Alerts & Action Workflow
        </h1>
        <p className="text-xs text-[var(--text-muted)] mt-0.5">
          Severity-classified risk alerts, supporting evidence, and human-in-the-loop intervention approvals
        </p>
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {/* Pending Protective Action Approvals */}
      <div className="panel-card p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
            Risk Action Approval Queue (PAPER Mode Only)
          </h2>
          <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B]">
            {visibleActions.filter((a) => a.status === "PENDING_APPROVAL").length} Pending Approval
          </span>
        </div>
        {visibleActions.length === 0 ? (
          <div className="text-xs text-[var(--text-muted)]">No protective action requests recorded.</div>
        ) : (
          <div className="space-y-2.5">
            {visibleActions.map((act) => (
              <div key={act.id} className="subtle-surface p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[#C66A32] font-bold">{act.action_type}</span>
                    <span className="px-2 py-0.5 rounded-full bg-[var(--bg-surface)] border border-[var(--border-subtle)] font-mono text-[10px]">
                      {act.execution_mode}
                    </span>
                    <span className="text-[var(--text-muted)]">
                      Strategy: <strong>{strategyNames[act.strategy_id] || act.strategy_id}</strong>
                    </span>
                    <span className="text-[var(--text-muted)]">Size Mult: {act.target_size_multiplier}x</span>
                    <span
                      className={`font-semibold ${
                        act.status === "EXECUTED"
                          ? "text-[#27865B]"
                          : act.status === "REJECTED"
                          ? "text-[#D94B43]"
                          : "text-[#E6A23C]"
                      }`}
                    >
                      {act.status}
                    </span>
                  </div>
                  <div className="text-[11px] font-mono text-[var(--text-muted)] mt-1">
                    Requested: {act.requested_at.slice(0, 19)}Z
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/tuner?strategy=${act.strategy_id}&autoImprove=1`}
                    className="btn-secondary px-3 py-1.5 text-xs text-[#C66A32] border-[#C66A32]/40"
                  >
                    <Sparkles className="h-3.5 w-3.5" /> Improve my settings
                  </Link>
                  {act.status === "PENDING_APPROVAL" && (
                    <>
                      <button
                        onClick={() => setConfirmAction({ id: act.id, kind: "approve", label: act.action_type })}
                        className="btn-primary px-3 py-1.5 text-xs"
                      >
                        <Check className="h-3.5 w-3.5" /> Approve (Paper)
                      </button>
                      <button
                        onClick={() => setConfirmAction({ id: act.id, kind: "reject", label: act.action_type })}
                        className="btn-secondary px-3 py-1.5 text-xs"
                      >
                        <X className="h-3.5 w-3.5" /> Reject
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Filters */}
      <div className="panel-card p-3.5 flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="h-4 w-4 text-[var(--text-muted)] absolute left-3 top-2.5" />
          <input
            className="input-dark pl-9 text-xs"
            placeholder="Search alerts by strategy, category, or message..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select
          className="input-dark w-52 text-xs"
          value={strategyFilter}
          onChange={(e) => setStrategyFilter(e.target.value)}
          aria-label="Filter by strategy"
        >
          <option value="">All Strategies</option>
          {Object.entries(strategyNames).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <select className="input-dark w-44 text-xs" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
          <option value="">All Severities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
        <select className="input-dark w-52 text-xs" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
          <option value="">All Categories</option>
          <option value="REGIME_CHANGE">REGIME_CHANGE</option>
          <option value="STRATEGY_DECAY">STRATEGY_DECAY</option>
          <option value="DRAWDOWN_BREACH">DRAWDOWN_BREACH</option>
          <option value="HIGH_VOLATILITY">HIGH_VOLATILITY</option>
          <option value="DATA_STALE">DATA_STALE</option>
          <option value="DATA_UNAVAILABLE">DATA_UNAVAILABLE</option>
        </select>
        <select className="input-dark w-40 text-xs" value={sortBy} onChange={(e) => setSortBy(e.target.value as any)}>
          <option value="newest">Sort: Newest</option>
          <option value="severity">Sort: Severity</option>
        </select>
      </div>

      {/* Alert List */}
      <div className="panel-card p-5 space-y-3">
        <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
          Alert Stream ({visibleAlerts.length})
        </h2>
        {loading ? (
          <SkeletonBlock lines={4} />
        ) : visibleAlerts.length === 0 ? (
          <EmptyState title="No matching alerts" description="All strategies are clear for the selected severity and category filters." />
        ) : (
          <div className="space-y-2.5">
            {visibleAlerts.map((a) => {
              const expanded = expandedAlertId === a.id;
              return (
                <div key={a.id} className="subtle-surface p-4 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <SeverityBadge severity={a.severity} />
                        <span className="font-semibold text-[var(--text-primary)]">{a.category}</span>
                        {strategyNames[a.strategy_id] && (
                          <span className="text-[#C66A32] font-semibold">· {strategyNames[a.strategy_id]}</span>
                        )}
                        <span className="text-[11px] font-mono text-[var(--text-muted)]">via {a.detection_source}</span>
                        {a.suppressed && <span className="text-[10px] font-semibold text-[#E6A23C]">[COOLDOWN SUPPRESSED]</span>}
                        {a.resolved && <span className="text-[10px] font-semibold text-[#27865B]">[RESOLVED]</span>}
                      </div>
                      <p className="text-[var(--text-primary)] text-[13px]">{a.message}</p>
                      <div className="text-[11px] font-mono text-[var(--text-muted)]">{a.timestamp.slice(0, 19)}Z</div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        onClick={() => setExpandedAlertId(expanded ? null : a.id)}
                        className="btn-secondary px-2.5 py-1 text-xs"
                      >
                        {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                        Details
                      </button>
                      {a.incident_id && (
                        <Link to={`/forensic?incident=${a.incident_id}`} className="btn-secondary px-2.5 py-1 text-xs">
                          Forensic Autopsy
                        </Link>
                      )}
                      {!a.acknowledged && (
                        <button onClick={() => ackAlert(a.id)} className="btn-secondary px-2.5 py-1 text-xs">
                          Acknowledge
                        </button>
                      )}
                      {!a.resolved && (
                        <button onClick={() => resolveAlert(a.id)} className="btn-secondary px-2.5 py-1 text-xs text-[#27865B]">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Resolve
                        </button>
                      )}
                    </div>
                  </div>

                  {expanded && (
                    <div className="border-t border-[var(--border-subtle)] pt-2.5 text-xs text-[var(--text-muted)] grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <div>
                        <strong>Triggered Condition:</strong> {a.category}
                      </div>
                      <div>
                        <strong>Status:</strong> {a.resolved ? "Resolved" : a.acknowledged ? "Acknowledged" : "Open"}
                      </div>
                      <div>
                        <strong>Recommended Action:</strong> Inspect Strategy Health & Forensic Autopsy
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(confirmAction)}
        title={confirmAction?.kind === "approve" ? `Approve ${confirmAction.label} (Paper)?` : `Reject ${confirmAction?.label}?`}
        description="Confirming records this decision in VIGIL's immutable audit log."
        confirmLabel={confirmAction?.kind === "approve" ? "Approve Action" : "Reject Action"}
        tone={confirmAction?.kind === "reject" ? "danger" : "primary"}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => confirmAction && reviewAction(confirmAction.id, confirmAction.kind)}
      />
    </div>
  );
};
