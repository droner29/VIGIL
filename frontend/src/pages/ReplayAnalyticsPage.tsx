import React, { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { History, Play } from "lucide-react";
import { apiRequest } from "../api/client";
import { SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const ReplayAnalyticsPage: React.FC = () => {
  const { pushToast } = useToast();
  const [strategies, setStrategies] = useState<any[]>([]);
  const [replays, setReplays] = useState<any[]>([]);
  const [selectedReplay, setSelectedReplay] = useState<any>(null);

  const [strategyId, setStrategyId] = useState("");
  const [name, setName] = useState("Zero-Lookahead Evaluation Run");
  const [trainRatio, setTrainRatio] = useState(0.4);
  const [slippageBps, setSlippageBps] = useState(5.0);
  const [costBps, setCostBps] = useState(3.0);
  const [runCalibration, setRunCalibration] = useState(true);
  const [running, setRunning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadReplays = async (targetStrategyId: string, isCancelled?: () => boolean) => {
    setLoading(true);
    setReplays([]);
    setSelectedReplay(null);
    setError(null);
    try {
      const qs = targetStrategyId ? `?strategy_id=${encodeURIComponent(targetStrategyId)}` : "";
      const res = await apiRequest<{ items: any[] }>(`/replay${qs}`);
      if (isCancelled?.()) return;
      const items = res.items || [];
      setReplays(items);
      if (items.length) {
        const detail = await apiRequest(`/replay/${items[0].id}/results`);
        if (!isCancelled?.()) {
          setSelectedReplay(detail);
        }
      }
    } catch (err: any) {
      if (!isCancelled?.()) {
        setError(err?.message || "Failed to load replay runs.");
      }
    } finally {
      if (!isCancelled?.()) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    let active = true;
    apiRequest<{ items: any[] }>("/strategies")
      .then((res) => {
        if (!active) return;
        setStrategies(res.items || []);
        if (res.items?.length) setStrategyId(res.items[0].id);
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
    if (!strategyId) return;
    let cancelled = false;
    loadReplays(strategyId, () => cancelled);
    return () => {
      cancelled = true;
    };
  }, [strategyId]);

  const handleRunReplay = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!strategyId) return;
    setRunning(true);
    setError(null);
    try {
      const res = await apiRequest<{ replay_id: string }>("/replay", {
        method: "POST",
        body: JSON.stringify({
          strategy_id: strategyId,
          name,
          train_ratio: Number(trainRatio),
          slippage_bps: Number(slippageBps),
          transaction_cost_bps: Number(costBps),
          run_calibration: runCalibration,
        }),
      });
      await loadReplays(strategyId);
      const detail = await apiRequest(`/replay/${res.replay_id}/results`);
      setSelectedReplay(detail);
      pushToast("Replay Completed", "Historical guarded vs. unguarded metrics computed.", "success");
    } catch (err: any) {
      setError(err?.message || "Replay failed.");
    } finally {
      setRunning(false);
    }
  };

  const selectRun = async (id: string) => {
    const detail = await apiRequest(`/replay/${id}/results`);
    setSelectedReplay(detail);
  };

  const m = selectedReplay?.metrics;
  const cal = selectedReplay?.run?.config?.calibration;
  const estLossesAvoidedPct = m ? Math.max(0, m.unguarded_max_drawdown_pct - m.guarded_max_drawdown_pct) : 0;
  const estInterventionCostBps = m ? m.interventions_count * (Number(slippageBps) + Number(costBps)) : 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
          <History className="h-6 w-6 text-[#C66A32]" /> Replay Analytics
        </h1>
        <p className="text-xs text-[var(--text-muted)] mt-0.5">
          Chronological zero-lookahead simulations comparing Unguarded vs. VIGIL-Guarded execution
        </p>
      </div>

      <div className="subtle-surface border-[#E6A23C]/40 px-4 py-2.5 text-xs text-[#75452F] dark:text-[#E9A36B]">
        <strong>Historical Simulation Notice:</strong> All replay equity curves and avoided-loss metrics come directly from VIGIL&apos;s historical replay engine and represent simulated backtest outcomes, not actual live performance.
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {/* Replay Config Form */}
      <form onSubmit={handleRunReplay} className="panel-card p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3 items-end text-xs">
        <div className="lg:col-span-2">
          <label className="block text-[var(--text-muted)] mb-1">Strategy</label>
          <select className="input-dark text-xs" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[var(--text-muted)] mb-1">Train Split</label>
          <input
            type="number"
            step="0.05"
            min="0.2"
            max="0.75"
            className="input-dark font-mono text-xs"
            value={trainRatio}
            onChange={(e) => setTrainRatio(Number(e.target.value))}
          />
        </div>
        <div>
          <label className="block text-[var(--text-muted)] mb-1">Slippage (bps)</label>
          <input
            type="number"
            step="1"
            className="input-dark font-mono text-xs"
            value={slippageBps}
            onChange={(e) => setSlippageBps(Number(e.target.value))}
          />
        </div>
        <div>
          <label className="block text-[var(--text-muted)] mb-1">Fees (bps)</label>
          <input
            type="number"
            step="1"
            className="input-dark font-mono text-xs"
            value={costBps}
            onChange={(e) => setCostBps(Number(e.target.value))}
          />
        </div>
        <label className="flex items-center gap-2 pb-2 text-[var(--text-primary)]">
          <input type="checkbox" checked={runCalibration} onChange={(e) => setRunCalibration(e.target.checked)} />
          Calibrate
        </label>
        <button type="submit" disabled={running || !strategyId} className="btn-primary h-10">
          <Play className="h-3.5 w-3.5" /> {running ? "Running..." : "Run Replay"}
        </button>
      </form>

      {/* Replay History Selector */}
      {replays.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {replays.map((r) => (
            <button
              key={r.id}
              onClick={() => selectRun(r.id)}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition-all ${
                selectedReplay?.run?.id === r.id
                  ? "bg-[#C66A32] border-[#C66A32] text-white shadow-xs"
                  : "bg-[var(--bg-surface)] border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[#C66A32]"
              }`}
            >
              {r.name}
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <SkeletonBlock lines={5} />
      ) : m ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <Metric label="Detection Lead Time" value={`${m.detection_lead_time_bars} trades`} />
            <Metric label="Losses / DD Avoided" value={`${estLossesAvoidedPct.toFixed(2)}%`} tone="healthy" />
            <Metric label="False-Alarm Rate" value={`${(m.false_alarm_rate * 100).toFixed(1)}%`} />
            <Metric label="Interventions" value={`${m.interventions_count}`} />
            <Metric label="Est. Intervention Cost" value={`${estInterventionCostBps.toFixed(0)} bps`} />
            <Metric label="Guarded / Unguarded DD" value={`${m.guarded_max_drawdown_pct.toFixed(1)}% / ${m.unguarded_max_drawdown_pct.toFixed(1)}%`} tone="healthy" />
          </div>

          <div className="panel-card p-5">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
              Guarded vs. Unguarded Equity Curve (Base 100)
            </h2>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={m.timeline || []}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                  <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 10)} stroke="var(--chart-axis)" fontSize={10} />
                  <YAxis stroke="var(--chart-axis)" fontSize={11} domain={["auto", "auto"]} />
                  <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                  <Legend />
                  <Line type="monotone" dataKey="guarded_equity" stroke="#27865B" strokeWidth={2.5} dot={false} name="VIGIL Guarded Equity" />
                  <Line type="monotone" dataKey="unguarded_equity" stroke="#D94B43" strokeWidth={2} dot={false} name="Unguarded Equity" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          {cal && (
            <div className="panel-card p-5">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-1">
                Detector Threshold Calibration Sensitivity
              </h2>
              <p className="text-xs text-[var(--text-muted)] mb-3">
                Recommended: CUSUM k={cal.recommended.cusum_k}, h={cal.recommended.cusum_threshold}, PH delta={cal.recommended.ph_delta}, h={cal.recommended.ph_threshold}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-xs font-mono">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-left text-[var(--text-muted)] font-sans">
                      <th className="py-2 pr-3">CUSUM k</th>
                      <th className="py-2 pr-3">CUSUM h</th>
                      <th className="py-2 pr-3">PH delta</th>
                      <th className="py-2 pr-3">PH h</th>
                      <th className="py-2 pr-3">False Alarm Rate</th>
                      <th className="py-2">Detection Delay</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {(cal.sensitivity_grid || []).slice(0, 6).map((row: any, idx: number) => (
                      <tr key={idx}>
                        <td className="py-2 pr-3">{row.cusum_k}</td>
                        <td className="py-2 pr-3">{row.cusum_threshold}</td>
                        <td className="py-2 pr-3">{row.ph_delta}</td>
                        <td className="py-2 pr-3">{row.ph_threshold}</td>
                        <td className="py-2 pr-3">{(row.false_alarm_rate * 100).toFixed(1)}%</td>
                        <td className="py-2">{row.detection_delay ?? "Missed"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      ) : (
        <div className="panel-card p-8 text-center text-xs text-[var(--text-muted)]">
          Run a historical replay above to inspect guarded vs. unguarded performance.
        </div>
      )}
    </div>
  );
};

const Metric: React.FC<{ label: string; value: string; tone?: "default" | "healthy" | "critical" }> = ({
  label,
  value,
  tone = "default",
}) => {
  const cls = tone === "healthy" ? "text-[#27865B]" : tone === "critical" ? "text-[#D94B43]" : "text-[var(--text-primary)]";
  return (
    <div className="panel-card p-3.5">
      <div className="text-[11px] font-medium text-[var(--text-muted)]">{label}</div>
      <div className={`text-base font-mono font-bold mt-1 ${cls}`}>{value}</div>
    </div>
  );
};
