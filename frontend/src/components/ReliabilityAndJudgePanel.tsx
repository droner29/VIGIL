import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, Beaker, CheckCircle2, Database, ShieldAlert, TrendingDown } from "lucide-react";
import { apiRequest } from "../api/client";
import { useToast } from "./ui/VigilUI";

export const ReliabilityAndJudgePanel: React.FC<{ onScenarioRun?: () => void }> = ({
  onScenarioRun,
}) => {
  const { pushToast } = useToast();
  const [reliability, setReliability] = useState<any>(null);
  const [impact, setImpact] = useState<any>(null);
  const [scenario, setScenario] = useState("strategy_decay");
  const [maxDd, setMaxDd] = useState(6.0);
  const [cusumThresh, setCusumThresh] = useState(3.8);
  const [slippageBps, setSlippageBps] = useState(5.0);
  const [running, setRunning] = useState(false);
  const [scenarioResult, setScenarioResult] = useState<any>(null);

  const loadPanels = useCallback(() => {
    apiRequest("/reliability").then(setReliability).catch(() => null);
    apiRequest("/business-impact").then(setImpact).catch(() => null);
  }, []);

  useEffect(() => {
    loadPanels();
  }, [loadPanels]);

  const handleRunScenario = async () => {
    setRunning(true);
    try {
      const res = await apiRequest("/judge/scenario", {
        method: "POST",
        body: JSON.stringify({
          scenario,
          max_drawdown_pct: maxDd,
          cusum_threshold: cusumThresh,
          slippage_bps: slippageBps,
          seed: 42,
        }),
      });
      setScenarioResult(res);
      pushToast(
        "Judge Scenario Executed [SYNTHETIC]",
        `Grade ${res.health.grade} (${res.health.score.toFixed(1)}) · Policy: ${res.policy.recommended_action}`,
        "success"
      );
      loadPanels();
      onScenarioRun?.();
    } catch (e: any) {
      pushToast("Scenario Error", e?.message || "Failed executing judge scenario.", "error");
    } finally {
      setRunning(false);
    }
  };

  const m = impact?.measured_strategy_monitoring || {};
  const rep = impact?.historical_replay_evidence || {};
  const fresh = reliability?.freshness || {};
  const qual = reliability?.telemetry_quality || {};
  const mod = reliability?.model_reliability || {};

  return (
    <div className="space-y-5">
      {/* Row 1: Data Quality & Model Reliability Centre + Delta Business Value */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="panel-card p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <Database className="h-4 w-4 text-[#C66A32]" /> Data Quality &amp; Model Reliability Centre
            </h2>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                reliability?.fail_safe_suppressing_actions
                  ? "bg-[#D94B43]/15 text-[#D94B43]"
                  : "bg-[#27865B]/12 text-[#27865B]"
              }`}
            >
              {reliability?.fail_safe_suppressing_actions ? "FAIL-SAFE ACTIVE" : "MODELS NOMINAL"}
            </span>
          </div>

          <div className="subtle-surface p-2.5 rounded-xl text-[11px] font-semibold text-[#75452F] dark:text-[#E9A36B]">
            Fail-Safe Principle: {reliability?.fail_safe_policy || "NO DATA = NO UNJUSTIFIED AUTOMATED ACTION"}
          </div>

          <div className="grid grid-cols-2 gap-2.5 tabular-nums">
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Delta Connection</div>
              <div className="font-bold">{fresh.delta_connection_status || "DISCONNECTED"}</div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Latest HMM Model</div>
              <div className="font-mono font-bold">
                {mod.latest_hmm_version || "UNAVAILABLE"}{" "}
                {mod.hmm_converged === true ? "✓" : mod.hmm_converged === false ? "(Unconverged)" : ""}
              </div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Telemetry Completeness</div>
              <div className="font-bold">
                {qual.avg_completeness_score !== null && qual.avg_completeness_score !== undefined
                  ? `${qual.avg_completeness_score}%`
                  : "Awaiting SDK events"}
              </div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Out-of-Order / Clock Skew</div>
              <div className="font-bold">
                {qual.out_of_order_events ?? 0} OOO · {qual.max_clock_skew_ms ?? 0}ms
              </div>
            </div>
          </div>

          {(reliability?.warnings || []).length > 0 && (
            <div className="p-2.5 rounded-lg bg-[#E6A23C]/12 border border-[#E6A23C]/30 text-[11px] space-y-0.5">
              {reliability.warnings.slice(0, 2).map((w: string, idx: number) => (
                <div key={idx} className="flex items-center gap-1.5">
                  <ShieldAlert className="h-3.5 w-3.5 text-[#E6A23C] shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Measured Delta Business Value & Replay Evidence */}
        <div className="panel-card p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <TrendingDown className="h-4 w-4 text-[#27865B]" /> Delta Exchange Business Value Evidence
            </h2>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#27865B]/12 text-[#27865B]">
              MEASURED TELEMETRY + REPLAY
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 tabular-nums">
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Monitored Strats</div>
              <div className="text-base font-bold">{m.strategies_actively_monitored ?? 0}</div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Decay Incidents</div>
              <div className="text-base font-bold text-[#C66A32]">{m.genuine_deterioration_events ?? 0}</div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Approval Rate</div>
              <div className="text-base font-bold">{m.recommendation_acceptance_rate_pct ?? 0}%</div>
            </div>
            <div className="subtle-surface p-2.5 rounded-lg">
              <div className="text-[10px] text-[var(--text-muted)]">Replay DD Avoided</div>
              <div className="text-base font-bold text-[#27865B]">{rep.avg_drawdown_avoided_pct ?? 0}%</div>
            </div>
          </div>

          <p className="text-[11px] text-[var(--text-muted)] leading-relaxed">
            <strong>Commercial Distinction:</strong> VIGIL targets post-deployment risk &amp; statistical decay intelligence (distinct from Delta&apos;s strategy creation builder) while requiring <strong>zero new Delta servers or infrastructure</strong>. Counterfactual replay outcomes are explicitly labelled historical simulations, never guaranteed revenue claims.
          </p>
        </div>
      </div>

      {/* Row 2: Interactive Judge-Readiness Lab (Configurable Scenarios) */}
      <div className="panel-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <Beaker className="h-4 w-4 text-[#C66A32]" /> Interactive Judge-Readiness Scenario Lab [SYNTHETIC]
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Change any scenario or risk threshold to test HMM, CUSUM/Page-Hinkley, Hard Limits, Policy Gate, Forensic Autopsy &amp; Guarded Replay live.
            </p>
          </div>
          <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B]">
            SYNTHETIC TEST DATASET · NON-LIVE
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs items-end">
          <div className="sm:col-span-2 lg:col-span-1">
            <label className="block text-[var(--text-muted)] mb-1">Scenario Preset</label>
            <select value={scenario} onChange={(e) => setScenario(e.target.value)} className="input-dark w-full text-xs">
              <option value="strategy_decay">Gradual Strategy Decay</option>
              <option value="regime_transition">Regime Transition</option>
              <option value="severe_drawdown">Hard Drawdown Breach</option>
              <option value="high_volatility_spike">Volatility Spike</option>
              <option value="stable_market_short_strangle">Healthy Baseline</option>
              <option value="missing_feed">Missing Feed Fail-Safe</option>
            </select>
          </div>
          <div>
            <label className="block text-[var(--text-muted)] mb-1">Max Drawdown (%)</label>
            <input
              type="number"
              min={1}
              max={50}
              step={0.5}
              value={maxDd}
              onChange={(e) => setMaxDd(Number(e.target.value))}
              className="input-dark w-full font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-[var(--text-muted)] mb-1">CUSUM Threshold</label>
            <input
              type="number"
              min={1}
              max={15}
              step={0.2}
              value={cusumThresh}
              onChange={(e) => setCusumThresh(Number(e.target.value))}
              className="input-dark w-full font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-[var(--text-muted)] mb-1">Slippage (bps)</label>
            <input
              type="number"
              min={0}
              max={50}
              step={1}
              value={slippageBps}
              onChange={(e) => setSlippageBps(Number(e.target.value))}
              className="input-dark w-full font-mono text-xs"
            />
          </div>
          <button onClick={handleRunScenario} disabled={running} className="btn-primary text-xs w-full py-2.5">
            <Activity className="h-3.5 w-3.5" />
            {running ? "Running Pipeline..." : "Run Judge Scenario"}
          </button>
        </div>

        {scenarioResult && (
          <div className="subtle-surface p-4 rounded-xl border border-[#27865B]/30 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs">
            <div className="space-y-1">
              <div className="font-bold text-[#27865B] flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4" /> {scenarioResult.strategy_name}
              </div>
              <div className="tabular-nums text-[var(--text-primary)]">
                Health: <strong>Grade {scenarioResult.health.grade} ({scenarioResult.health.score.toFixed(1)})</strong> · Policy:{" "}
                <strong>{scenarioResult.policy.recommended_action}</strong>
                {scenarioResult.replay_summary
                  ? ` · Replay DD Avoided: ${scenarioResult.replay_summary.drawdown_avoided_pct}% (Lead: ${scenarioResult.replay_summary.detection_lead_time_bars} trades)`
                  : ""}
              </div>
            </div>
            <div className="flex flex-wrap gap-2 shrink-0">
              <Link to={`/strategies/${scenarioResult.strategy_id}`} className="btn-secondary text-xs py-1.5 px-3">
                Inspect Strategy
              </Link>
              <Link to="/replay" className="btn-secondary text-xs py-1.5 px-3">
                Replay Chart
              </Link>
              {scenarioResult.incident_id && (
                <Link to="/forensic" className="btn-primary text-xs py-1.5 px-3">
                  Forensic Autopsy
                </Link>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

