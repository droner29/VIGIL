import React, { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, HelpCircle } from "lucide-react";
import { apiRequest } from "../api/client";
import { SkeletonBlock } from "../components/ui/VigilUI";

export const DecayMeterPage: React.FC = () => {
  const [strategies, setStrategies] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [decay, setDecay] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openHelp, setOpenHelp] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    apiRequest<{ items: any[] }>("/strategies")
      .then((res) => {
        if (!active) return;
        setStrategies(res.items || []);
        if (res.items?.length) setSelectedId(res.items[0].id);
        else setLoading(false);
      })
      .catch((err) => {
        if (active) {
          setError(err?.message || "Failed to load strategies.");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    setLoading(true);
    setError(null);
    setDecay(null);
    apiRequest(`/strategies/${selectedId}/decay`)
      .then((res) => {
        if (active) setDecay(res);
      })
      .catch((err) => {
        if (active) setError(err?.message || "Failed to load decay telemetry.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const base = decay?.baseline;
  const latest = decay?.latest;
  const driftActive = latest && (latest.cusum_alert || latest.ph_alert);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
            <Activity className="h-6 w-6 text-[#C66A32]" /> Decay Detection (CUSUM & Page-Hinkley)
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Sequential change-point analytics comparing rolling strategy returns against calibrated baselines
          </p>
        </div>
        <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="input-dark w-72 text-xs" aria-label="Select strategy">
          {strategies.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {loading ? (
        <SkeletonBlock lines={5} />
      ) : latest && base ? (
        <>
          {/* Detection Banner */}
          <div
            className={`panel-card p-4 flex flex-wrap items-center justify-between gap-3 text-xs ${
              driftActive ? "border-[#D94B43]/40 bg-[#D94B43]/8" : "border-[#27865B]/35 bg-[#27865B]/8"
            }`}
          >
            <div>
              <div className={`font-bold text-sm ${driftActive ? "text-[#D94B43]" : "text-[#27865B]"}`}>
                {driftActive ? "STATISTICAL DECAY THRESHOLD TRIGGERED" : "EDGE STABILITY NOMINAL"}
              </div>
              <div className="text-[var(--text-muted)] mt-0.5">
                Model Output · Last evaluated {latest.timestamp?.slice(0, 19)}Z · Baseline v{base.version}
              </div>
            </div>
            <div className="flex items-center gap-2 font-mono text-[11px]">
              <span className="px-2.5 py-1 rounded-full bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                CUSUM Trigger: {latest.cusum_alert ? "YES" : "NO"}
              </span>
              <span className="px-2.5 py-1 rounded-full bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                Page-Hinkley Trigger: {latest.ph_alert ? "YES" : "NO"}
              </span>
            </div>
          </div>

          {/* Metrics with Plain-Language Statistical Tooltips */}
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <MetricBox
              label="Baseline Mean Ret"
              value={`${(base.mean_return * 100).toFixed(3)}%`}
              help="Average trade return measured during the strategy's clean reference baseline period."
              isOpen={openHelp === "base"}
              onToggle={() => setOpenHelp(openHelp === "base" ? null : "base")}
            />
            <MetricBox
              label="Rolling Mean Ret"
              value={`${(latest.rolling_mean_return * 100).toFixed(3)}%`}
              help="Recent moving average trade return compared directly against the baseline return."
              isOpen={openHelp === "roll"}
              onToggle={() => setOpenHelp(openHelp === "roll" ? null : "roll")}
            />
            <MetricBox
              label="CUSUM / Thresh"
              value={`${latest.cusum_stat.toFixed(2)} / ${latest.cusum_threshold.toFixed(1)}`}
              tone={latest.cusum_alert ? "critical" : "default"}
              help="Cumulative Sum (CUSUM) accumulates standardized negative return surprises. Crossing the threshold signals sustained performance decay."
              isOpen={openHelp === "cusum"}
              onToggle={() => setOpenHelp(openHelp === "cusum" ? null : "cusum")}
            />
            <MetricBox
              label="Page-Hinkley / Thresh"
              value={`${latest.ph_stat.toFixed(4)} / ${latest.ph_threshold.toFixed(3)}`}
              tone={latest.ph_alert ? "critical" : "default"}
              help="Page-Hinkley detects persistent downward shifts in average trade returns even when individual losses are moderate."
              isOpen={openHelp === "ph"}
              onToggle={() => setOpenHelp(openHelp === "ph" ? null : "ph")}
            />
            <MetricBox
              label="Rolling Win Rate"
              value={`${(latest.rolling_win_rate * 100).toFixed(1)}%`}
              help={`Proportion of profitable trades over the rolling window (baseline: ${(base.win_rate * 100).toFixed(1)}%).`}
              isOpen={openHelp === "wr"}
              onToggle={() => setOpenHelp(openHelp === "wr" ? null : "wr")}
            />
            <MetricBox
              label="Drawdown"
              value={`${latest.drawdown_pct.toFixed(2)}%`}
              tone={latest.drawdown_pct > 5 ? "critical" : "healthy"}
              help="Peak-to-trough percentage decline across the strategy's observed trade equity curve."
              isOpen={openHelp === "dd"}
              onToggle={() => setOpenHelp(openHelp === "dd" ? null : "dd")}
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="panel-card p-5">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
                CUSUM Statistic vs Threshold
              </h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={decay.timeline || []}>
                    <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                    <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 10)} stroke="var(--chart-axis)" fontSize={10} />
                    <YAxis stroke="var(--chart-axis)" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                    <Legend />
                    <Line type="monotone" dataKey="cusum_stat" stroke="#C66A32" strokeWidth={2.5} dot={false} name="CUSUM Stat" />
                    <Line type="monotone" dataKey="cusum_threshold" stroke="#D94B43" strokeDasharray="4 4" dot={false} name="Threshold" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel-card p-5">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
                Page-Hinkley Statistic & Drawdown %
              </h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={decay.timeline || []}>
                    <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                    <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 10)} stroke="var(--chart-axis)" fontSize={10} />
                    <YAxis yAxisId="left" stroke="var(--chart-axis)" fontSize={11} />
                    <YAxis yAxisId="right" orientation="right" stroke="var(--chart-axis)" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                    <Legend />
                    <Line yAxisId="left" type="monotone" dataKey="ph_stat" stroke="#75452F" strokeWidth={2} dot={false} name="Page-Hinkley" />
                    <Line yAxisId="right" type="monotone" dataKey="drawdown_pct" stroke="#D94B43" strokeWidth={2} dot={false} name="Drawdown %" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="panel-card p-5">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-3">
              Recent Trade Observations
            </h2>
            <div className="overflow-x-auto max-h-64">
              <table className="w-full text-xs font-mono">
                <thead>
                  <tr className="border-b border-[var(--border-subtle)] text-left text-[var(--text-muted)] font-sans">
                    <th className="py-2 pr-3">Trade ID</th>
                    <th className="py-2 pr-3">Timestamp</th>
                    <th className="py-2 pr-3">Return</th>
                    <th className="py-2 pr-3">Net PnL</th>
                    <th className="py-2">Slippage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {(decay.trades || []).slice(-25).reverse().map((t: any) => (
                    <tr key={t.id} className="hover:bg-[var(--bg-hover)]/50">
                      <td className="py-2 pr-3">{t.trade_id}</td>
                      <td className="py-2 pr-3 text-[var(--text-muted)]">{t.timestamp.slice(0, 19)}Z</td>
                      <td className={`py-2 pr-3 font-semibold ${t.trade_return >= 0 ? "text-[#27865B]" : "text-[#D94B43]"}`}>
                        {(t.trade_return * 100).toFixed(3)}%
                      </td>
                      <td className="py-2 pr-3">{t.net_pnl.toFixed(2)}</td>
                      <td className="py-2 text-[var(--text-muted)]">{t.slippage}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : (
        <div className="panel-card p-8 text-center text-xs text-[var(--text-muted)]">
          No decay detector telemetry found for this strategy.
        </div>
      )}
    </div>
  );
};

const MetricBox: React.FC<{
  label: string;
  value: string;
  help: string;
  isOpen: boolean;
  onToggle: () => void;
  tone?: "default" | "healthy" | "critical";
}> = ({ label, value, help, isOpen, onToggle, tone = "default" }) => {
  const cls = tone === "healthy" ? "text-[#27865B]" : tone === "critical" ? "text-[#D94B43]" : "text-[var(--text-primary)]";
  return (
    <div className="panel-card p-3.5 relative">
      <div className="flex items-center justify-between gap-1">
        <span className="text-[11px] font-medium text-[var(--text-muted)]">{label}</span>
        <button
          type="button"
          onClick={onToggle}
          title={help}
          className="text-[var(--text-muted)] hover:text-[#C66A32]"
          aria-label={`Explain ${label}`}
        >
          <HelpCircle className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className={`text-sm font-mono font-bold mt-1.5 ${cls}`}>{value}</div>
      {isOpen && (
        <div className="mt-2 p-2 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-[11px] text-[var(--text-primary)] leading-snug">
          {help}
        </div>
      )}
    </div>
  );
};
