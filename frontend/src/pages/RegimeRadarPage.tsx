import React, { useEffect, useState } from "react";
import { Area, AreaChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Radar } from "lucide-react";
import { apiRequest } from "../api/client";
import { RegimeBadge } from "../components/GradeBadge";
import { SkeletonBlock } from "../components/ui/VigilUI";

export const RegimeRadarPage: React.FC = () => {
  const [strategies, setStrategies] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [rangeLimit, setRangeLimit] = useState<"all" | "100" | "40">("all");
  const [regimeData, setRegimeData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
    setRegimeData(null);
    apiRequest(`/strategies/${selectedId}/regime`)
      .then((res) => {
        if (active) setRegimeData(res);
      })
      .catch((err) => {
        if (active) setError(err?.message || "Failed to load regime intelligence.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const latest = regimeData?.latest;
  const mv = regimeData?.model_version;
  const gmm = regimeData?.gmm_benchmark;
  const feats = regimeData?.latest_features;
  const rawTimeline = regimeData?.timeline || [];
  const timeline =
    rangeLimit === "40" ? rawTimeline.slice(-40) : rangeLimit === "100" ? rawTimeline.slice(-100) : rawTimeline;

  const regimeConfidence = latest
    ? Math.max(latest.prob_stable, latest.prob_transition, latest.prob_high_vol) * 100
    : 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
            <Radar className="h-6 w-6 text-[#C66A32]" /> Regime Radar (Gaussian HMM)
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Causal forward-only latent state inference ranked by training-period realized volatility
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="input-dark w-64 text-xs"
            aria-label="Select strategy"
          >
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.instrument})
              </option>
            ))}
          </select>
          <select
            value={rangeLimit}
            onChange={(e) => setRangeLimit(e.target.value as typeof rangeLimit)}
            className="input-dark w-40 text-xs"
            aria-label="Select time range"
          >
            <option value="all">Full Timeline</option>
            <option value="100">Last 100 Bars</option>
            <option value="40">Last 40 Bars</option>
          </select>
        </div>
      </div>

      <div className="subtle-surface border-[#E6A23C]/40 px-4 py-2.5 text-xs text-[#75452F] dark:text-[#E9A36B]">
        <strong>Model Transparency:</strong> Regime probabilities are causal posterior likelihoods computed by the fitted Gaussian HMM — never hardcoded labels or guaranteed forecasts.
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl">
          {error}
        </div>
      )}

      {loading ? (
        <SkeletonBlock lines={5} />
      ) : latest ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-4">
            <div className="panel-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Detected Regime</div>
              <div className="mt-2">
                <RegimeBadge regime={latest.predicted_regime} />
              </div>
            </div>
            <div className="panel-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Regime Confidence</div>
              <div className="text-xl font-mono font-bold text-[#C66A32] mt-1">{regimeConfidence.toFixed(1)}%</div>
            </div>
            <ProbCard label="P(Stable)" prob={latest.prob_stable} tone="healthy" />
            <ProbCard label="P(Transition)" prob={latest.prob_transition} tone="warning" />
            <ProbCard label="P(High Vol)" prob={latest.prob_high_vol} tone="critical" />
            <div className="panel-card p-4">
              <div className="text-[11px] text-[var(--text-muted)]">Realized Vol / VIX</div>
              <div className="text-base font-mono font-bold text-[var(--text-primary)] mt-1">
                {(latest.realized_vol * 100).toFixed(2)}% / {latest.india_vix ? latest.india_vix.toFixed(2) : "N/A"}
              </div>
            </div>
          </div>

          <div className="panel-card p-5">
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-4">
              Historical Regime Posterior Probabilities
            </h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={timeline}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                  <XAxis dataKey="timestamp" tickFormatter={(v) => v.slice(5, 16)} stroke="var(--chart-axis)" fontSize={10} />
                  <YAxis domain={[0, 1]} stroke="var(--chart-axis)" fontSize={11} />
                  <Tooltip contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 12 }} />
                  <Legend />
                  <Area type="monotone" dataKey="prob_stable" stackId="1" stroke="#27865B" fill="#27865B" fillOpacity={0.35} name="Low-Vol (Stable)" />
                  <Area type="monotone" dataKey="prob_transition" stackId="1" stroke="#E6A23C" fill="#E6A23C" fillOpacity={0.45} name="Transition" />
                  <Area type="monotone" dataKey="prob_high_vol" stackId="1" stroke="#D94B43" fill="#D94B43" fillOpacity={0.45} name="High Volatility" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="panel-card p-5 space-y-2.5 text-xs">
              <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-2">
                HMM Metadata & GMM Benchmark
              </h3>
              <Row label="HMM Version" val={`${mv?.version} (converged: ${String(mv?.converged)}, iter=${mv?.n_iter})`} />
              <Row label="Last Inference" val={latest.timestamp} />
              <Row label="HMM Log-Likelihood" val={mv?.log_likelihood?.toFixed(2) ?? "—"} />
              <Row label="GMM Benchmark Regime" val={`${latest.benchmark_gmm_regime || "N/A"} (LL: ${gmm?.log_likelihood?.toFixed(2) ?? "—"})`} highlight />
            </div>

            <div className="panel-card p-5 space-y-3 text-xs">
              <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                Market Trend & Feature Telemetry
              </h3>
              {feats ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 font-mono">
                  <MiniBox label="Log Return" val={feats.log_return.toFixed(5)} />
                  <MiniBox label="Realized Vol" val={feats.realized_vol.toFixed(4)} />
                  <MiniBox label="ATR" val={feats.atr.toFixed(5)} />
                  <MiniBox label="RSI" val={feats.rsi.toFixed(2)} />
                  <MiniBox label="Volume Z-Score" val={feats.volume_zscore.toFixed(2)} />
                  <MiniBox label="Trend Strength" val={feats.trend_strength.toFixed(3)} />
                </div>
              ) : (
                <div className="text-[var(--text-muted)]">No features computed.</div>
              )}
            </div>
          </div>
        </>
      ) : (
        <div className="panel-card p-8 text-center text-xs text-[var(--text-muted)]">
          No regime predictions available for this strategy. Upload market bars and evaluate pipeline.
        </div>
      )}
    </div>
  );
};

const ProbCard: React.FC<{ label: string; prob: number; tone: "healthy" | "warning" | "critical" }> = ({ label, prob, tone }) => {
  const cls = tone === "healthy" ? "text-[#27865B]" : tone === "warning" ? "text-[#C5821A] dark:text-[#E6A23C]" : "text-[#D94B43]";
  return (
    <div className="panel-card p-4">
      <div className="text-[11px] text-[var(--text-muted)]">{label}</div>
      <div className={`text-xl font-mono font-bold mt-1 ${cls}`}>{(prob * 100).toFixed(1)}%</div>
    </div>
  );
};

const Row: React.FC<{ label: string; val: string; highlight?: boolean }> = ({ label, val, highlight }) => (
  <div className="subtle-surface px-3.5 py-2 flex justify-between gap-3">
    <span className="text-[var(--text-muted)]">{label}</span>
    <span className={`font-mono font-semibold ${highlight ? "text-[#C66A32]" : "text-[var(--text-primary)]"}`}>{val}</span>
  </div>
);

const MiniBox: React.FC<{ label: string; val: string }> = ({ label, val }) => (
  <div className="subtle-surface p-2.5">
    <div className="text-[10px] font-sans text-[var(--text-muted)]">{label}</div>
    <div className="font-semibold text-[var(--text-primary)] mt-0.5">{val}</div>
  </div>
);
