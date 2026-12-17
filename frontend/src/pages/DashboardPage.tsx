import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Check,
  Layers,
  RefreshCw,
  ShieldCheck,
  Wallet,
  X,
} from "lucide-react";
import { apiRequest } from "../api/client";
import { GradeBadge, RegimeBadge, SeverityBadge, SyntheticTag } from "../components/GradeBadge";
import { ConfirmDialog, KpiCard, SkeletonBlock, useToast } from "../components/ui/VigilUI";
import { ReliabilityAndJudgePanel } from "../components/ReliabilityAndJudgePanel";
import { useAuth } from "../context/AuthContext";

const GRADE_COLORS: Record<string, string> = {
  A: "#27865B",
  B: "#4CA77B",
  C: "#E6A23C",
  D: "#C66A32",
  E: "#D94B43",
  UNSCORED: "#8B7B70",
};

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const [data, setData] = useState<any>(null);
  const [deltaWatchlist, setDeltaWatchlist] = useState<any[]>([]);
  const [deltaStatus, setDeltaStatus] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastSynced, setLastSynced] = useState<string | null>(null);

  const [strategyFilter, setStrategyFilter] = useState("");
  const [instrumentFilter, setInstrumentFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [allStrategyOptions, setAllStrategyOptions] = useState<any[]>([]);
  const [timeWindow, setTimeWindow] = useState<"all" | "30" | "15">("all");
  const [pendingConfirm, setPendingConfirm] = useState<{ id: string; decision: "approve" | "reject" } | null>(null);

  const loadDashboard = async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      if (strategyFilter) params.set("strategy_id", strategyFilter);
      if (instrumentFilter) params.set("instrument", instrumentFilter);
      if (statusFilter) params.set("status", statusFilter);
      const res = await apiRequest(`/dashboard?${params.toString()}`);
      setData(res);
      if (!strategyFilter && !instrumentFilter && !statusFilter && Array.isArray(res?.strategies)) {
        setAllStrategyOptions(res.strategies);
      }
      setLastSynced(new Date().toLocaleTimeString());

      apiRequest("/delta/markets?underlying=BTC")
        .then((m) => setDeltaWatchlist((m.perpetuals || []).slice(0, 4)))
        .catch(() => null);
      apiRequest("/delta/status")
        .then(setDeltaStatus)
        .catch(() => null);
    } catch (err: any) {
      setError(err?.message || "Failed to load dashboard.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, [strategyFilter, instrumentFilter, statusFilter]);

  const handleActionDecision = async (actionId: string, decision: "approve" | "reject") => {
    try {
      await apiRequest(`/actions/${actionId}/${decision}`, {
        method: "POST",
        body: JSON.stringify({ note: `${decision} from VIGIL Overview` }),
      });
      pushToast(
        decision === "approve" ? "Action Approved (Paper)" : "Action Rejected",
        "Decision recorded in VIGIL audit log.",
        decision === "approve" ? "success" : "info"
      );
      await loadDashboard();
    } catch (err: any) {
      pushToast("Action Error", err?.message || `Failed to ${decision} action.`, "error");
    } finally {
      setPendingConfirm(null);
    }
  };

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <SkeletonBlock lines={2} />
        <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <SkeletonBlock key={i} lines={2} />
          ))}
        </div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="panel-card p-6 border-[#D94B43]/40 text-[#D94B43] text-sm font-medium">
        {error}
      </div>
    );
  }

  const metrics = data?.metrics || {};
  const strategies = data?.strategies || [];
  const strategyDropdownOptions = allStrategyOptions.length > 0 ? allStrategyOptions : strategies;
  const instrumentDropdownOptions = Array.from(
    new Set(strategyDropdownOptions.map((s: any) => s.instrument).filter(Boolean))
  ) as string[];
  const rawTimeline = data?.health_timeline || [];
  const timeline =
    timeWindow === "15"
      ? rawTimeline.slice(-15)
      : timeWindow === "30"
      ? rawTimeline.slice(-30)
      : rawTimeline;

  const healthyCount = metrics.grade_ab_count ?? 0;
  const atRiskCount = (metrics.grade_c_count ?? 0) + (metrics.grade_de_count ?? 0);
  const scored = strategies.filter((s: any) => s.health_score != null);
  const avgPortfolioHealth =
    scored.length > 0
      ? scored.reduce((acc: number, s: any) => acc + Number(s.health_score), 0) / scored.length
      : null;

  const livePositionsCount = (deltaStatus?.positions || []).length;
  const exposureLabel =
    livePositionsCount > 0
      ? `${livePositionsCount} Live Delta Pos`
      : `${metrics.total_strategies ?? 0} Monitored`;

  const firstName = user?.full_name?.split(" ")[0] || "Trader";

  return (
    <div className="space-y-6">
      {/* Greeting & Status Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-[#C66A32]">
            {getGreeting()}, {firstName}
          </div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] mt-0.5">
            Portfolio Risk Overview
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            Real-time statistical edge surveillance, market regime exposure, and Delta Exchange guardrails
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {lastSynced && (
            <span className="text-xs text-[var(--text-muted)]">
              Synced at {lastSynced}
            </span>
          )}
          <button onClick={loadDashboard} className="btn-secondary">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <Link to="/delta" className="btn-primary">
            Open Delta Guard
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>

      {/* Filters */}
      <div className="panel-card p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <select
          value={strategyFilter}
          onChange={(e) => setStrategyFilter(e.target.value)}
          className="input-dark text-xs"
          aria-label="Filter by strategy"
        >
          <option value="">All Strategies</option>
          {strategyDropdownOptions.map((s: any) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>

        <select
          value={instrumentFilter}
          onChange={(e) => setInstrumentFilter(e.target.value)}
          className="input-dark text-xs"
          aria-label="Filter by instrument"
        >
          <option value="">All Instruments</option>
          {instrumentDropdownOptions.map((inst) => (
            <option key={inst} value={inst}>
              {inst}
            </option>
          ))}
        </select>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-dark text-xs"
          aria-label="Filter by monitoring status"
        >
          <option value="">All Statuses</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="PAUSED">PAUSED</option>
          <option value="STOPPED">STOPPED</option>
        </select>

        <select
          value={timeWindow}
          onChange={(e) => setTimeWindow(e.target.value as typeof timeWindow)}
          className="input-dark text-xs"
          aria-label="Select chart range"
        >
          <option value="all">Timeline: All Snapshots</option>
          <option value="30">Timeline: Last 30 Points</option>
          <option value="15">Timeline: Last 15 Points</option>
        </select>
      </div>

      {/* 5 Primary KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          label="Monitored Strategies"
          value={metrics.total_strategies ?? 0}
          icon={<Layers className="h-4 w-4" />}
          subtext={`Feed: ${metrics.feed_status || "READY"}`}
          tone="brand"
        />
        <KpiCard
          label="Healthy Strategies"
          value={healthyCount}
          icon={<ShieldCheck className="h-4 w-4" />}
          subtext="Grade A & B (Intact / Stable)"
          tone="healthy"
        />
        <KpiCard
          label="Strategies at Risk"
          value={atRiskCount}
          icon={<Activity className="h-4 w-4" />}
          subtext="Grade C, D & E (Drift / Weak)"
          tone={atRiskCount > 0 ? "warning" : "healthy"}
        />
        <KpiCard
          label="Active Alerts"
          value={metrics.active_alerts ?? 0}
          icon={<AlertTriangle className="h-4 w-4" />}
          subtext="Unresolved risk incidents"
          tone={(metrics.active_alerts ?? 0) > 0 ? "critical" : "healthy"}
        />
        <KpiCard
          label="Portfolio Exposure"
          value={avgPortfolioHealth !== null ? `${avgPortfolioHealth.toFixed(0)}/100` : exposureLabel}
          icon={<Wallet className="h-4 w-4" />}
          subtext={avgPortfolioHealth !== null ? `Mean health score · ${exposureLabel}` : exposureLabel}
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="panel-card p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Strategy Health Distribution
            </h2>
            <span className="text-[11px] text-[var(--text-muted)]">Grades A–E</span>
          </div>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.grade_distribution || []}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="grade" stroke="var(--chart-axis)" fontSize={11} />
                <YAxis allowDecimals={false} stroke="var(--chart-axis)" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--tooltip-bg)",
                    borderColor: "var(--tooltip-border)",
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="count" radius={[8, 8, 0, 0]}>
                  {(data?.grade_distribution || []).map((entry: any) => (
                    <Cell key={entry.grade} fill={GRADE_COLORS[entry.grade] || "#C66A32"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="panel-card p-5 lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Portfolio Health Timeline (0–100)
            </h2>
            <span className="text-[11px] text-[var(--text-muted)]">Showing {timeline.length} snapshots</span>
          </div>
          {timeline.length === 0 ? (
            <div className="h-56 flex items-center justify-center text-xs text-[var(--text-muted)]">
              No health snapshots evaluated yet.
            </div>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={timeline}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="timestamp"
                    tickFormatter={(v) => v.slice(5, 16).replace("T", " ")}
                    stroke="var(--chart-axis)"
                    fontSize={10}
                  />
                  <YAxis domain={[0, 100]} stroke="var(--chart-axis)" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--tooltip-bg)",
                      borderColor: "var(--tooltip-border)",
                      borderRadius: 12,
                      fontSize: 12,
                    }}
                  />
                  <Line type="monotone" dataKey="health_score" stroke="#C66A32" strokeWidth={2.5} dot={false} name="Health Score" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Strategy Watchlist + Regime & Live Delta Watchlist */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="panel-card p-5 lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Overall Portfolio Health
            </h2>
            <Link to="/strategies" className="text-xs font-semibold text-[#C66A32] hover:underline">
              Manage Strategies →
            </Link>
          </div>
          {strategies.length === 0 ? (
            <div className="text-xs text-[var(--text-muted)] py-8 text-center">
              No strategies registered. Register a strategy in My Strategies to start monitoring.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-[var(--border-subtle)] text-left text-[var(--text-muted)]">
                    <th className="py-2.5 pr-3 font-medium">Strategy</th>
                    <th className="py-2.5 pr-3 font-medium">Instrument</th>
                    <th className="py-2.5 pr-3 font-medium">Regime</th>
                    <th className="py-2.5 pr-3 font-medium">Score</th>
                    <th className="py-2.5 pr-3 font-medium">Grade</th>
                    <th className="py-2.5 font-medium">Feed</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {strategies.map((s: any) => (
                    <tr key={s.id} className="hover:bg-[var(--bg-hover)]/60 transition-colors">
                      <td className="py-3 pr-3">
                        <Link to={`/strategies/${s.id}`} className="font-semibold text-[var(--text-primary)] hover:text-[#C66A32]">
                          {s.name}
                        </Link>
                        <div className="flex items-center gap-1.5 mt-0.5">
                          <span className="text-[11px] font-mono text-[var(--text-muted)]">{s.strategy_identifier}</span>
                          <SyntheticTag isSynthetic={s.is_synthetic} />
                        </div>
                      </td>
                      <td className="py-3 pr-3 font-mono">{s.instrument}</td>
                      <td className="py-3 pr-3">
                        <RegimeBadge regime={s.regime} />
                      </td>
                      <td className="py-3 pr-3 font-mono font-semibold">
                        {s.health_score != null ? s.health_score.toFixed(1) : "—"}
                      </td>
                      <td className="py-3 pr-3">
                        <GradeBadge grade={s.grade} />
                      </td>
                      <td className="py-3 text-[11px] font-semibold">
                        <span className={s.data_status === "OK" ? "text-[#27865B]" : "text-[#D94B43]"}>
                          {s.data_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="space-y-5">
          <div className="panel-card p-5 space-y-3">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Current Market Regime
            </h2>
            <div className="space-y-2 text-xs">
              {Object.entries(data?.regime_overview || {}).map(([regime, count]: [string, any]) => (
                <div key={regime} className="flex items-center justify-between subtle-surface px-3 py-2.5">
                  <RegimeBadge regime={regime} />
                  <span className="font-semibold text-[var(--text-primary)]">{count} strategies</span>
                </div>
              ))}
            </div>
          </div>

          <div className="panel-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                Live Market Watchlist
              </h2>
              <Link to="/delta" className="text-xs font-semibold text-[#C66A32] hover:underline">
                Delta Guard →
              </Link>
            </div>
            {deltaWatchlist.length === 0 ? (
              <div className="text-xs text-[var(--text-muted)]">Connect Delta feed in Delta Exchange tab.</div>
            ) : (
              <div className="space-y-2 text-xs">
                {deltaWatchlist.map((t: any) => (
                  <div key={t.symbol} className="subtle-surface px-3 py-2 flex items-center justify-between">
                    <span className="font-mono font-semibold text-[var(--text-primary)]">{t.symbol}</span>
                    <span className="font-mono font-semibold text-[#C66A32]">
                      ${Number(t.mark_price).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Recent Risk Incidents & System Activity / Pending Approvals */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="panel-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Recent Risk Incidents
            </h2>
            <Link to="/alerts" className="text-xs font-semibold text-[#C66A32] hover:underline">
              Risk Alerts →
            </Link>
          </div>
          {(data?.recent_incidents || []).length === 0 ? (
            <div className="text-xs text-[var(--text-muted)] py-4">No recent risk incidents.</div>
          ) : (
            <div className="space-y-2">
              {data.recent_incidents.slice(0, 5).map((inc: any) => (
                <Link
                  key={inc.id}
                  to={`/forensic?incident=${inc.id}`}
                  className="subtle-surface p-3 flex items-center justify-between gap-3 hover:border-[#C66A32]/50 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <SeverityBadge severity={inc.severity} />
                      <span className="text-xs font-semibold text-[var(--text-primary)] truncate">{inc.title}</span>
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-1">{inc.status}</div>
                  </div>
                  <span className="text-xs text-[#C66A32] font-medium shrink-0">Autopsy →</span>
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="panel-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Recent System Activity & Approvals
            </h2>
            <Link to="/audit" className="text-xs font-semibold text-[#C66A32] hover:underline">
              Audit Logs →
            </Link>
          </div>
          {(data?.recent_recommendations || []).length === 0 ? (
            <div className="text-xs text-[var(--text-muted)] py-4">No protective actions queued.</div>
          ) : (
            <div className="space-y-2">
              {data.recent_recommendations.slice(0, 5).map((act: any) => (
                <div key={act.id} className="subtle-surface p-3 flex items-center justify-between gap-3 text-xs">
                  <div>
                    <div className="font-semibold text-[var(--text-primary)]">
                      {act.action_type} · <span className="text-[#C66A32]">{act.execution_mode}</span>
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">
                      Status: {act.status} · {act.requested_at.slice(0, 19)}Z
                    </div>
                  </div>
                  {act.status === "PENDING_APPROVAL" && (
                    <div className="flex gap-1.5">
                      <button
                        onClick={() => setPendingConfirm({ id: act.id, decision: "approve" })}
                        className="btn-primary px-2.5 py-1 text-xs"
                        aria-label="Approve action"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => setPendingConfirm({ id: act.id, decision: "reject" })}
                        className="btn-secondary px-2.5 py-1 text-xs"
                        aria-label="Reject action"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(pendingConfirm)}
        title={pendingConfirm?.decision === "approve" ? "Approve Protective Action (Paper)?" : "Reject Protective Action?"}
        description="VIGIL requires explicit trader confirmation before recording any risk intervention decision."
        confirmLabel={pendingConfirm?.decision === "approve" ? "Approve Action" : "Reject Action"}
        tone={pendingConfirm?.decision === "reject" ? "danger" : "primary"}
        onCancel={() => setPendingConfirm(null)}
        onConfirm={() => pendingConfirm && handleActionDecision(pendingConfirm.id, pendingConfirm.decision)}
      />

      <ReliabilityAndJudgePanel onScenarioRun={loadDashboard} />
    </div>
  );
};
