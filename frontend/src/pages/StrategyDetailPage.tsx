import React, { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Play, Sparkles, Upload } from "lucide-react";
import { apiRequest } from "../api/client";
import { GradeBadge, RegimeBadge, SeverityBadge, SyntheticTag } from "../components/GradeBadge";
import { SkeletonBlock, useToast } from "../components/ui/VigilUI";

const TABS = ["Overview", "Performance", "Regime", "Decay", "Incidents", "Audit"] as const;
type TabType = (typeof TABS)[number];

export const StrategyDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { pushToast } = useToast();
  const [tab, setTab] = useState<TabType>("Overview");
  const [detail, setDetail] = useState<any>(null);
  const [history, setHistory] = useState<any>(null);
  const [regime, setRegime] = useState<any>(null);
  const [decay, setDecay] = useState<any>(null);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [audits, setAudits] = useState<any[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async (isCancelled?: () => boolean) => {
    if (!id) return;
    try {
      const [d, h, r, dc, al, au] = await Promise.all([
        apiRequest(`/strategies/${id}`),
        apiRequest(`/strategies/${id}/history`),
        apiRequest(`/strategies/${id}/regime`),
        apiRequest(`/strategies/${id}/decay`),
        apiRequest(`/strategies/${id}/alerts`),
        apiRequest(`/audit?strategy_id=${id}&limit=50`),
      ]);
      if (isCancelled?.()) return;
      setDetail(d);
      setHistory(h);
      setRegime(r);
      setDecay(dc);
      setAlerts(al.items || []);
      setAudits(au.items || []);
    } catch (err: any) {
      if (!isCancelled?.()) {
        setError(err?.message || "Failed to load strategy details.");
      }
    }
  };

  useEffect(() => {
    let cancelled = false;
    setDetail(null);
    setHistory(null);
    setRegime(null);
    setDecay(null);
    setAlerts([]);
    setAudits([]);
    setError(null);
    setStatusMsg(null);
    loadAll(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [id]);

  const handleUpload = async (kind: "market" | "trades", file: File) => {
    if (!id) return;
    setError(null);
    setStatusMsg(`Uploading ${kind} dataset...`);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await apiRequest(`/ingest/${kind}/${id}`, { method: "POST", body: fd });
      const msg =
        kind === "market"
          ? `Ingested ${res.inserted_bars} market bars.`
          : `Ingested ${res.inserted_trades} trades.`;
      setStatusMsg(msg);
      pushToast("Dataset Ingested", msg, "success");
      await loadAll();
    } catch (err: any) {
      setError(err?.message || `Failed to ingest ${kind} CSV.`);
      setStatusMsg(null);
    }
  };

  const handleEvaluate = async () => {
    if (!id) return;
    setError(null);
    setStatusMsg("Running Regime Radar, Decay Detection, Health Engine & Policy Gate...");
    try {
      const res = await apiRequest(`/strategies/${id}/evaluate`, { method: "POST" });
      const msg = `Evaluated: Grade ${res.health.grade} (${res.health.health_score.toFixed(1)}), Action=${res.recommended_action}`;
      setStatusMsg(msg);
      pushToast("Pipeline Evaluated", msg, "success");
      await loadAll();
    } catch (err: any) {
      setError(err?.message || "Evaluation failed.");
    }
  };

  if (error && !detail) return <div className="panel-card p-6 text-[#D94B43] text-sm">{error}</div>;
  if (!detail) return <SkeletonBlock lines={6} />;

  const s = detail.strategy;
  const lh = detail.latest_health;
  const perf = detail.performance;

  return (
    <div className="space-y-6">
      <div className="panel-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-bold text-[#75452F] dark:text-[#E9A36B]">{s.name}</h1>
            <GradeBadge grade={lh?.grade} showLabel />
            <SyntheticTag isSynthetic={s.is_synthetic} />
          </div>
          <div className="text-xs text-[var(--text-muted)] mt-1">
            <span className="font-mono">{s.strategy_identifier}</span> · {s.exchange} {s.instrument} · {s.strategy_type} · {s.timeframe} · Status:{" "}
            <span className="font-semibold text-[#C66A32]">{s.status}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="btn-secondary cursor-pointer">
            <Upload className="h-3.5 w-3.5 text-[#C66A32]" /> Market CSV
            <input
              type="file"
              accept=".csv,.parquet"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && handleUpload("market", e.target.files[0])}
            />
          </label>
          <label className="btn-secondary cursor-pointer">
            <Upload className="h-3.5 w-3.5 text-[#C66A32]" /> Trade CSV
            <input
              type="file"
              accept=".csv,.parquet"
              className="hidden"
              onChange={(e) => e.target.files?.[0] && handleUpload("trades", e.target.files[0])}
            />
          </label>
          <button onClick={handleEvaluate} className="btn-primary">
            <Play className="h-3.5 w-3.5" /> Evaluate Pipeline
          </button>
          <Link to={`/tuner?strategy=${s.id}&autoImprove=1`} className="btn-secondary border-[#C66A32]/50 text-[#C66A32]">
            <Sparkles className="h-3.5 w-3.5" /> Improve my settings
          </Link>
        </div>
      </div>

      {statusMsg && (
        <div className="subtle-surface border-[#C66A32]/30 px-4 py-2.5 text-xs font-medium text-[#75452F] dark:text-[#E9A36B]">
          {statusMsg}
        </div>
      )}
      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[var(--border-subtle)] pb-2">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-2 text-xs font-semibold rounded-xl transition-all ${
              tab === t
                ? "bg-[#C66A32] text-white shadow-xs"
                : "text-[var(--text-muted)] hover:text-[#75452F] hover:bg-[var(--bg-hover)]"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "Overview" && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <StatBox label="Health Score" value={lh ? `${lh.health_score.toFixed(1)} / 100` : "—"} />
            <StatBox label="Drawdown" value={`${perf.drawdown_pct.toFixed(2)}%`} />
            <StatBox label="Rolling Win Rate" value={`${(perf.rolling_win_rate * 100).toFixed(1)}%`} />
            <StatBox label="Profit Factor" value={perf.rolling_profit_factor.toFixed(2)} />
            <StatBox label="Bars / Trades" value={`${detail.counts.market_bars} / ${detail.counts.trades}`} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="panel-card p-5">
              <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
                Normalized Risk Components (0–100)
              </h3>
              {lh ? (
                <div className="space-y-3 text-xs">
                  <RiskBar label="Regime Risk (R)" val={lh.regime_risk} />
                  <RiskBar label="Decay Risk (D)" val={lh.decay_risk} />
                  <RiskBar label="Volatility Risk (V)" val={lh.volatility_risk} />
                  <RiskBar label="Drawdown Risk (L)" val={lh.drawdown_risk} />
                </div>
              ) : (
                <div className="text-xs text-[var(--text-muted)]">Not evaluated yet.</div>
              )}
            </div>

            <div className="panel-card p-5">
              <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
                Latest Risk-Policy Recommendations
              </h3>
              {(detail.recent_policies || []).length === 0 ? (
                <div className="text-xs text-[var(--text-muted)]">No policy decisions recorded.</div>
              ) : (
                <div className="space-y-2.5 text-xs">
                  {detail.recent_policies.slice(0, 5).map((p: any) => (
                    <div key={p.id} className="subtle-surface p-3">
                      <div className="flex justify-between font-semibold">
                        <span className="text-[#C66A32]">{p.recommended_action}</span>
                        <span className="font-mono text-[11px] text-[var(--text-muted)]">{p.timestamp.slice(0, 19)}Z</span>
                      </div>
                      <div className="text-[var(--text-primary)] mt-1">{p.reason}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {tab === "Performance" && (
        <div className="panel-card p-5">
          <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
            Cumulative Equity Curve (Base 100)
          </h3>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history?.trade_curve || []}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 10)} stroke="var(--chart-axis)" fontSize={10} />
                <YAxis stroke="var(--chart-axis)" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                <Line type="monotone" dataKey="equity" stroke="#27865B" strokeWidth={2.5} dot={false} name="Equity (Base 100)" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {tab === "Regime" && (
        <div className="panel-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
              Forward-Only HMM Regime Probabilities
            </h3>
            <RegimeBadge regime={regime?.latest?.predicted_regime} />
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={regime?.timeline || []}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 16)} stroke="var(--chart-axis)" fontSize={10} />
                <YAxis domain={[0, 1]} stroke="var(--chart-axis)" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                <Line type="monotone" dataKey="prob_stable" stroke="#27865B" strokeWidth={2} dot={false} name="P(Stable)" />
                <Line type="monotone" dataKey="prob_transition" stroke="#E6A23C" strokeWidth={2} dot={false} name="P(Transition)" />
                <Line type="monotone" dataKey="prob_high_vol" stroke="#D94B43" strokeWidth={2} dot={false} name="P(High Vol)" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {tab === "Decay" && (
        <div className="panel-card p-5 space-y-3">
          <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
            CUSUM & Threshold Trajectory
          </h3>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={decay?.timeline || []}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 10)} stroke="var(--chart-axis)" fontSize={10} />
                <YAxis stroke="var(--chart-axis)" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                <Line type="monotone" dataKey="cusum_stat" stroke="#C66A32" strokeWidth={2.5} dot={false} name="CUSUM" />
                <Line type="monotone" dataKey="cusum_threshold" stroke="#D94B43" strokeDasharray="4 4" dot={false} name="CUSUM Threshold" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {tab === "Incidents" && (
        <div className="panel-card p-5 space-y-2.5">
          <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-2">
            Strategy Alerts & Incidents
          </h3>
          {alerts.length === 0 ? (
            <div className="text-xs text-[var(--text-muted)]">No alerts triggered for this strategy.</div>
          ) : (
            alerts.map((a) => (
              <div key={a.id} className="subtle-surface p-3.5 flex items-center justify-between text-xs">
                <div>
                  <div className="flex items-center gap-2">
                    <SeverityBadge severity={a.severity} />
                    <span className="font-semibold text-[var(--text-primary)]">{a.category}</span>
                  </div>
                  <div className="text-[var(--text-muted)] mt-1">{a.message}</div>
                </div>
                <span className="font-mono text-[var(--text-muted)]">{a.timestamp.slice(0, 19)}Z</span>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "Audit" && (
        <div className="panel-card p-5">
          <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-3">
            Strategy Audit Trail
          </h3>
          <div className="space-y-2 text-xs font-mono">
            {audits.map((au) => (
              <div key={au.id} className="subtle-surface px-3.5 py-2.5 flex justify-between gap-4">
                <span className="text-[#C66A32] font-semibold">{au.event_type}</span>
                <span className="text-[var(--text-muted)] truncate flex-1">{JSON.stringify(au.details)}</span>
                <span className="text-[var(--text-muted)] shrink-0">{au.timestamp.slice(0, 19)}Z</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

const StatBox: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="panel-card p-4">
    <div className="text-[11px] font-medium text-[var(--text-muted)]">{label}</div>
    <div className="text-lg font-mono font-bold text-[var(--text-primary)] mt-1">{value}</div>
  </div>
);

const RiskBar: React.FC<{ label: string; val: number }> = ({ label, val }) => {
  const color = val >= 70 ? "bg-[#D94B43]" : val >= 45 ? "bg-[#E6A23C]" : "bg-[#27865B]";
  return (
    <div>
      <div className="flex justify-between mb-1">
        <span className="font-medium text-[var(--text-primary)]">{label}</span>
        <span className="font-mono font-semibold text-[var(--text-muted)]">{val.toFixed(1)}</span>
      </div>
      <div className="h-2 bg-[var(--bg-canvas)] rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full transition-all duration-300`} style={{ width: `${Math.min(100, val)}%` }} />
      </div>
    </div>
  );
};
