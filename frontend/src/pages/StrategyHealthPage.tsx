import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Info, ShieldAlert, Sparkles } from "lucide-react";
import { apiRequest } from "../api/client";
import { GradeBadge } from "../components/GradeBadge";
import { SkeletonBlock } from "../components/ui/VigilUI";

type ComponentKey = "R" | "D" | "V" | "L";

const COMPONENT_INFO: Record<
  ComponentKey,
  { title: string; weight: string; description: string; thresholdNote: string }
> = {
  R: {
    title: "Regime Risk (R)",
    weight: "25% Weight",
    description:
      "Measures exposure to unstable or high-volatility market regimes inferred causally by the 3-state Gaussian HMM.",
    thresholdNote: "Elevated above 45 during Transition regimes; critical above 70 in High Volatility.",
  },
  D: {
    title: "Strategy Decay Risk (D)",
    weight: "35% Weight",
    description:
      "Captures statistical edge deterioration using standardized negative-shift CUSUM and Page-Hinkley change-point statistics.",
    thresholdNote: "Primary early-warning driver when rolling win rate or mean trade return diverges from baseline.",
  },
  V: {
    title: "Volatility Risk (V)",
    weight: "15% Weight",
    description:
      "Monitors realized return volatility & ATR expansion relative to the strategy's historical baseline distribution.",
    thresholdNote: "Spikes when intraday volatility expands beyond calibrated regime bounds.",
  },
  L: {
    title: "Drawdown Risk (L)",
    weight: "25% Weight",
    description:
      "Tracks live peak-to-trough drawdown against the strategy's configured maximum drawdown hard limit.",
    thresholdNote: "Breaching the hard limit triggers an automatic Grade E override regardless of composite score.",
  },
};

export const StrategyHealthPage: React.FC = () => {
  const [strategies, setStrategies] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [healthData, setHealthData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeComp, setActiveComp] = useState<ComponentKey>("D");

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
    setHealthData(null);
    apiRequest(`/strategies/${selectedId}/health`)
      .then((res) => {
        if (active) setHealthData(res);
      })
      .catch((err) => {
        if (active) setError(err?.message || "Failed to load strategy health.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const latest = healthData?.latest;
  const score = latest ? Number(latest.health_score) : 0;
  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (Math.max(0, Math.min(100, score)) / 100) * circumference;
  const ringColor =
    score >= 70 ? "#27865B" : score >= 50 ? "#E6A23C" : score >= 30 ? "#C66A32" : "#D94B43";

  const compValues: Record<ComponentKey, number> = {
    R: latest?.regime_risk ?? 0,
    D: latest?.decay_risk ?? 0,
    V: latest?.volatility_risk ?? 0,
    L: latest?.drawdown_risk ?? 0,
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B]">Strategy Health</h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Composite normalized risk scoring (0.25R + 0.35D + 0.15V + 0.25L) with hard-limit overrides
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="input-dark w-72 text-xs" aria-label="Select strategy">
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          {selectedId && (
            <Link to={`/tuner?strategy=${selectedId}&autoImprove=1`} className="btn-primary px-4 py-2 text-xs">
              <Sparkles className="h-3.5 w-3.5" /> Improve my settings
            </Link>
          )}
        </div>
      </div>

      {/* Grade Scale Legend */}
      <div className="panel-card p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs font-semibold">
        <span className="text-[#27865B]">A: Intact (85–100)</span>
        <span className="text-[#27865B]">B: Stable (70–84.99)</span>
        <span className="text-[#C5821A] dark:text-[#E6A23C]">C: Drift (50–69.99)</span>
        <span className="text-[#C66A32]">D: Weak (30–49.99)</span>
        <span className="text-[#D94B43]">E: Dead (0–29.99 / Hard Limit)</span>
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {loading || !healthData ? (
        <SkeletonBlock lines={5} />
      ) : latest ? (
        <>
          {latest.hard_limit_breached && (
            <div className="bg-[#D94B43]/12 border border-[#D94B43]/40 rounded-2xl p-4 flex items-center gap-3 text-xs text-[#D94B43] font-semibold">
              <ShieldAlert className="h-5 w-5 shrink-0" />
              <span>HARD LIMIT OVERRIDE ACTIVE: {latest.hard_limit_reason}</span>
            </div>
          )}

          {/* Hero Circular Gauge + Clickable Component Cards */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="panel-card p-6 lg:col-span-4 flex flex-col items-center justify-center text-center space-y-3">
              <div className="relative h-36 w-36 flex items-center justify-center">
                <svg className="h-36 w-36 -rotate-90" viewBox="0 0 140 140">
                  <circle cx="70" cy="70" r={radius} stroke="var(--border-subtle)" strokeWidth="10" fill="none" />
                  <circle
                    cx="70"
                    cy="70"
                    r={radius}
                    stroke={ringColor}
                    strokeWidth="10"
                    strokeLinecap="round"
                    fill="none"
                    strokeDasharray={circumference}
                    strokeDashoffset={dashOffset}
                    className="transition-all duration-700 ease-out"
                  />
                </svg>
                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-3xl font-extrabold text-[var(--text-primary)]">{score.toFixed(1)}</span>
                  <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Health Score</span>
                </div>
              </div>
              <GradeBadge grade={latest.grade} showLabel />
              <div className="text-[11px] font-mono text-[var(--text-muted)]">
                Model: {latest.model_version} · Baseline: {latest.baseline_version}
              </div>
            </div>

            <div className="lg:col-span-8 space-y-4">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {(["R", "D", "V", "L"] as ComponentKey[]).map((key) => {
                  const val = compValues[key];
                  const selected = activeComp === key;
                  const valColor = val >= 70 ? "text-[#D94B43]" : val >= 45 ? "text-[#C66A32]" : "text-[#27865B]";
                  return (
                    <button
                      key={key}
                      onClick={() => setActiveComp(key)}
                      className={`panel-card p-4 text-left transition-all ${
                        selected ? "border-[#C66A32] ring-2 ring-[#C66A32]/20" : "hover:border-[#C66A32]/40"
                      }`}
                    >
                      <div className="text-[11px] font-medium text-[var(--text-muted)]">{COMPONENT_INFO[key].title}</div>
                      <div className={`text-2xl font-mono font-bold mt-1 ${valColor}`}>{val.toFixed(1)}</div>
                      <div className="text-[10px] text-[#C66A32] mt-1 font-semibold">
                        {COMPONENT_INFO[key].weight} · Click to inspect
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Clicked Risk Component Detail Panel */}
              <div className="panel-card p-5 space-y-2.5 bg-gradient-to-br from-[var(--bg-surface)] to-[#E9A36B]/10">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-bold text-[#75452F] dark:text-[#E9A36B]">
                    <Info className="h-4 w-4 text-[#C66A32]" />
                    {COMPONENT_INFO[activeComp].title} — Score {compValues[activeComp].toFixed(1)} / 100
                  </div>
                  <span className="text-xs font-semibold text-[#C66A32]">{COMPONENT_INFO[activeComp].weight}</span>
                </div>
                <p className="text-xs text-[var(--text-primary)] leading-relaxed">
                  {COMPONENT_INFO[activeComp].description}
                </p>
                <p className="text-xs text-[var(--text-muted)]">{COMPONENT_INFO[activeComp].thresholdNote}</p>
                {(latest.explanation_json?.factors || []).length > 0 && (
                  <div className="pt-2 border-t border-[var(--border-subtle)]">
                    <div className="text-[11px] font-semibold uppercase text-[var(--text-muted)] mb-1">
                      Supporting Evidence Factors
                    </div>
                    <ul className="space-y-1 text-xs text-[var(--text-primary)] list-disc pl-4">
                      {latest.explanation_json.factors.map((f: string, idx: number) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="panel-card p-5 lg:col-span-2">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
                Historical Health Score Trajectory
              </h2>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={healthData.history || []}>
                    <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                    <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 16)} stroke="var(--chart-axis)" fontSize={10} />
                    <YAxis domain={[0, 100]} stroke="var(--chart-axis)" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                    <Area type="monotone" dataKey="health_score" stroke="#C66A32" fill="#E9A36B" fillOpacity={0.28} strokeWidth={2.5} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel-card p-5 space-y-3">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                Grade Transitions
              </h2>
              {(healthData.grade_transitions || []).length === 0 ? (
                <div className="text-xs text-[var(--text-muted)]">No grade transitions recorded yet.</div>
              ) : (
                <div className="space-y-2 text-xs font-mono max-h-60 overflow-y-auto">
                  {healthData.grade_transitions.map((t: any, i: number) => (
                    <div key={i} className="subtle-surface px-3 py-2 flex justify-between items-center">
                      <span>
                        {t.from} → <strong className="text-[#C66A32]">{t.to}</strong> ({t.score.toFixed(1)})
                      </span>
                      <span className="text-[11px] text-[var(--text-muted)]">{t.timestamp.slice(0, 16)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      ) : (
        <div className="panel-card p-8 text-center text-xs text-[var(--text-muted)]">
          No health snapshot evaluated for this strategy.
        </div>
      )}
    </div>
  );
};
