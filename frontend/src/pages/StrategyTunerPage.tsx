import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Download,
  History,
  Lock,
  RotateCcw,
  Settings2,
  ShieldCheck,
  Sliders,
  Sparkles,
  X,
} from "lucide-react";
import { apiRequest } from "../api/client";
import { GradeBadge, RegimeBadge } from "../components/GradeBadge";
import { ConfirmDialog, EmptyState, SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const StrategyTunerPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const initialParamStrategy = searchParams.get("strategy") || "";
  const autoImprove = searchParams.get("autoImprove") === "1";
  const { pushToast } = useToast();

  const [strategies, setStrategies] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string>(initialParamStrategy);
  const [registry, setRegistry] = useState<any[]>([]);
  const [tunerState, setTunerState] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [improving, setImproving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [expandedTech, setExpandedTech] = useState<Record<string, boolean>>({});
  const [showAllParams, setShowAllParams] = useState(false);
  const [showAdapterPanel, setShowAdapterPanel] = useState(false);
  const [confirmApplyOpen, setConfirmApplyOpen] = useState(false);
  const [confirmRollbackVer, setConfirmRollbackVer] = useState<number | null>(null);

  // Adapter configuration draft state
  const [adapterType, setAdapterType] = useState("VIGIL_AGENT_SDK");
  const [adapterEnv, setAdapterEnv] = useState("PAPER");
  const [adapterEndpoint, setAdapterEndpoint] = useState("");
  const [adapterSecret, setAdapterSecret] = useState("");
  const [supportedParams, setSupportedParams] = useState<string[]>([]);
  const [savingAdapter, setSavingAdapter] = useState(false);

  const syncDraftFromProfile = (state: any) => {
    const prof = state?.profile;
    if (!prof) return;
    setAdapterType(prof.adapter_type || "VIGIL_AGENT_SDK");
    setAdapterEnv(prof.environment || "PAPER");
    setAdapterEndpoint(prof.adapter_endpoint || "");
    setAdapterSecret("");
    setSupportedParams(prof.supported_parameters || []);
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      apiRequest<{ items: any[] }>("/strategies"),
      apiRequest<{ parameters: any[] }>("/tuner/registry"),
    ])
      .then(([sRes, regRes]) => {
        if (!active) return;
        const items = sRes.items || [];
        setStrategies(items);
        setRegistry(regRes.parameters || []);
        if (initialParamStrategy && items.some((x) => x.id === initialParamStrategy)) {
          setSelectedId(initialParamStrategy);
        } else if (items.length) {
          setSelectedId(items[0].id);
        } else {
          setLoading(false);
        }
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
    setTunerState(null);
    setExpandedTech({});
    apiRequest(`/tuner/strategies/${selectedId}`)
      .then(async (res) => {
        if (!active) return;
        setTunerState(res);
        syncDraftFromProfile(res);
        if (autoImprove && selectedId === initialParamStrategy) {
          setImproving(true);
          try {
            const imp = await apiRequest<any>(`/tuner/strategies/${selectedId}/improve`, { method: "POST" });
            if (active && imp?.state) {
              setTunerState(imp.state);
              syncDraftFromProfile(imp.state);
            }
          } finally {
            if (active) setImproving(false);
          }
        }
      })
      .catch((err) => {
        if (active) setError(err?.message || "Failed to load Strategy Tuner profile.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedId]);

  const handleImprove = async () => {
    if (!selectedId) return;
    setImproving(true);
    setError(null);
    try {
      const res = await apiRequest<any>(`/tuner/strategies/${selectedId}/improve`, { method: "POST" });
      setTunerState(res.state);
      syncDraftFromProfile(res.state);
      const count = res.recommendation?.changes?.length || 0;
      if (res.recommendation?.refusal_reason) {
        pushToast("Insufficient Telemetry", res.recommendation.refusal_reason, "info");
      } else {
        pushToast(
          "Risk Configuration Analyzed",
          count > 0 ? `Generated ${count} strategy-specific risk improvements.` : "Strategy limits already align with current health.",
          "success"
        );
      }
    } catch (err: any) {
      setError(err?.message || "Failed to analyze strategy settings.");
    } finally {
      setImproving(false);
    }
  };

  const handleApplyConfirmed = async () => {
    const rec = tunerState?.latest_recommendation;
    const prof = tunerState?.profile;
    if (!rec || !prof) return;
    setApplying(true);
    setError(null);
    try {
      const res = await apiRequest<any>(`/tuner/recommendations/${rec.id}/apply`, {
        method: "POST",
        body: JSON.stringify({
          expected_config_version: prof.config_version,
          explicit_approval: true,
          note: "Approved via VIGIL One-Click Strategy Tuner",
        }),
      });
      setTunerState(res.state);
      syncDraftFromProfile(res.state);
      pushToast("Settings Applied & Verified", `Updated configuration to v${res.new_version}.`, "success");
    } catch (err: any) {
      setError(err?.message || "Failed to apply settings.");
      pushToast("Configuration Update Blocked", err?.message || "Apply failed.", "error");
    } finally {
      setApplying(false);
      setConfirmApplyOpen(false);
    }
  };

  const handleReject = async () => {
    const rec = tunerState?.latest_recommendation;
    if (!rec) return;
    setError(null);
    try {
      const res = await apiRequest<any>(`/tuner/recommendations/${rec.id}/reject`, {
        method: "POST",
        body: JSON.stringify({ note: "Rejected by trader during Strategy Tuner review" }),
      });
      setTunerState(res.state);
      pushToast("Recommendation Rejected", "Current strategy configuration preserved.", "info");
    } catch (err: any) {
      setError(err?.message || "Failed to reject recommendation.");
    }
  };

  const handleExportJson = async () => {
    const rec = tunerState?.latest_recommendation;
    if (!rec) return;
    const data = await apiRequest<any>(`/tuner/recommendations/${rec.id}/export`);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vigil-config-${tunerState.strategy.strategy_identifier}-v${tunerState.profile.config_version}.json`;
    a.click();
    URL.revokeObjectURL(url);
    pushToast("Exported JSON", "Verified configuration recommendation downloaded for manual deployment.", "success");
  };

  const handleRollbackConfirmed = async () => {
    if (!selectedId || confirmRollbackVer == null) return;
    setError(null);
    try {
      const res = await apiRequest<any>(`/tuner/strategies/${selectedId}/rollback/${confirmRollbackVer}`, {
        method: "POST",
        body: JSON.stringify({ note: `Restored v${confirmRollbackVer} via Strategy Tuner UI` }),
      });
      setTunerState(res.state);
      syncDraftFromProfile(res.state);
      pushToast("Configuration Restored", `Rolled back to v${confirmRollbackVer} (now active as v${res.new_version}).`, "success");
    } catch (err: any) {
      setError(err?.message || "Rollback failed.");
    } finally {
      setConfirmRollbackVer(null);
    }
  };

  const handleSaveAdapter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    setSavingAdapter(true);
    setError(null);
    try {
      const res = await apiRequest<any>(`/tuner/strategies/${selectedId}/adapter`, {
        method: "PUT",
        body: JSON.stringify({
          adapter_type: adapterType,
          environment: adapterEnv,
          supported_parameters: supportedParams,
          adapter_endpoint: adapterEndpoint || null,
          adapter_secret: adapterSecret || null,
        }),
      });
      setTunerState(res);
      syncDraftFromProfile(res);
      setShowAdapterPanel(false);
      pushToast("Adapter Updated", `Registered ${adapterType} (${supportedParams.length} risk parameters).`, "success");
    } catch (err: any) {
      setError(err?.message || "Failed to update adapter configuration.");
    } finally {
      setSavingAdapter(false);
    }
  };

  const profile = tunerState?.profile;
  const ctx = tunerState?.status_context;
  const rec = tunerState?.latest_recommendation;
  const versions = tunerState?.version_history || [];
  const replay = rec?.replay_comparison;
  const changes: any[] = rec?.changes || [];
  const whatChanges = rec?.what_changes || {};
  const canApply = Boolean(rec && rec.status === "PENDING" && changes.length > 0 && !profile?.is_read_only && !rec.refusal_reason);

  return (
    <div className="space-y-6">
      {/* Header + Primary One-Click Action */}
      <div className="panel-card p-6 bg-gradient-to-br from-[#FFFFFF] via-[#FBF7F2] to-[#F3E6D8] dark:from-[#261F1B] dark:to-[#1E1815] flex flex-wrap items-center justify-between gap-4">
        <div className="max-w-2xl">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#C66A32] flex items-center gap-1.5">
            <Sliders className="h-3.5 w-3.5" /> VIGIL Strategy Tuner
          </div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] mt-0.5">
            Personalised Risk Limits & Execution Safeguards
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            VIGIL analyses this strategy&apos;s behaviour and suggests risk settings suited to its current health and operating conditions. Entry and exit alpha signals are never modified.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="input-dark w-64 text-xs"
            aria-label="Select strategy to tune"
          >
            {strategies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.instrument})
              </option>
            ))}
          </select>

          <button
            onClick={handleImprove}
            disabled={improving || loading || !selectedId}
            className="btn-primary px-5 py-2.5 text-sm shadow-sm"
          >
            <Sparkles className="h-4 w-4" />
            {improving ? "Analyzing Risk..." : "Improve my settings"}
          </button>
        </div>
      </div>

      {error && (
        <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-3 rounded-xl font-medium">
          {error}
        </div>
      )}

      {loading ? (
        <SkeletonBlock lines={6} />
      ) : !tunerState ? (
        <EmptyState title="No strategy selected" description="Register or select a monitored strategy to configure risk limits." />
      ) : (
        <>
          {/* Live Telemetry & Adapter Strip */}
          <div className="panel-card p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-bold text-[#75452F] dark:text-[#E9A36B]">{tunerState.strategy.name}</span>
              <GradeBadge grade={ctx?.health_grade} showLabel />
              {ctx?.regime && <RegimeBadge regime={ctx.regime} />}
              <span
                className={`px-2.5 py-0.5 rounded-full font-semibold ${
                  ctx?.data_status === "OK"
                    ? "bg-[#27865B]/12 text-[#27865B]"
                    : "bg-[#D94B43]/12 text-[#D94B43]"
                }`}
              >
                Data: {ctx?.data_status || "UNKNOWN"}
              </span>
              <span className="font-mono text-[var(--text-muted)]">
                Drawdown: <strong>{Number(ctx?.drawdown_pct || 0).toFixed(2)}%</strong> · Vol:{" "}
                <strong>{ctx?.realized_vol != null ? Number(ctx.realized_vol).toFixed(2) : "—"}</strong>
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`px-2.5 py-1 rounded-full font-mono text-[11px] font-semibold flex items-center gap-1 ${
                  profile?.is_read_only
                    ? "bg-[#E6A23C]/15 text-[#9C650C] dark:text-[#E6A23C] border border-[#E6A23C]/40"
                    : "bg-[#F8F3ED] dark:bg-[#2E2520] text-[#75452F] dark:text-[#E9A36B] border border-[var(--border-subtle)]"
                }`}
              >
                {profile?.is_read_only && <Lock className="h-3 w-3" />}
                {profile?.adapter_type} · {profile?.environment} · v{profile?.config_version}
              </span>
              <button
                type="button"
                onClick={() => setShowAdapterPanel((v) => !v)}
                className="btn-secondary px-3 py-1.5 text-xs"
              >
                <Settings2 className="h-3.5 w-3.5" /> Adapter Settings
              </button>
            </div>
          </div>

          {/* Adapter Registration Drawer */}
          {showAdapterPanel && (
            <form onSubmit={handleSaveAdapter} className="panel-card p-5 space-y-4 text-xs border-[#C66A32]/30">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                  Strategy Configuration Adapter & Parameter Scope
                </h2>
                <span className="text-[11px] text-[var(--text-muted)]">
                  Auto-Apply Policy: <strong>{profile?.auto_apply_policy?.enabled ? "BOUNDED ENABLED" : "OFF (Explicit Approval Required)"}</strong>
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <div>
                  <label className="block text-[var(--text-muted)] mb-1">Adapter Mode</label>
                  <select className="input-dark text-xs" value={adapterType} onChange={(e) => setAdapterType(e.target.value)}>
                    <option value="VIGIL_AGENT_SDK">VIGIL Agent SDK</option>
                    <option value="REST_WEBHOOK">REST Configuration API</option>
                    <option value="STRATEGY_ADAPTER">Registered Strategy Adapter</option>
                    <option value="DELTA_READONLY">Delta API Only (READ-ONLY)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[var(--text-muted)] mb-1">Environment</label>
                  <select className="input-dark text-xs" value={adapterEnv} onChange={(e) => setAdapterEnv(e.target.value)}>
                    <option value="PAPER">PAPER</option>
                    <option value="TESTNET">TESTNET</option>
                    <option value="LIVE">LIVE</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[var(--text-muted)] mb-1">REST Endpoint (optional)</label>
                  <input
                    className="input-dark text-xs font-mono"
                    placeholder="https://bot.internal/risk-config"
                    value={adapterEndpoint}
                    onChange={(e) => setAdapterEndpoint(e.target.value)}
                  />
                </div>
                <div>
                  <label className="block text-[var(--text-muted)] mb-1">Adapter Bearer Secret (write-only)</label>
                  <input
                    type="password"
                    className="input-dark text-xs font-mono"
                    placeholder="••••••••"
                    value={adapterSecret}
                    onChange={(e) => setAdapterSecret(e.target.value)}
                  />
                </div>
              </div>
              <div>
                <div className="text-[var(--text-muted)] mb-2 font-medium">
                  Supported Modifiable Risk Parameters ({supportedParams.length} selected)
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2">
                  {registry.map((param) => {
                    const checked = supportedParams.includes(param.key);
                    return (
                      <label key={param.key} className="subtle-surface px-2.5 py-1.5 flex items-center gap-2 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setSupportedParams((prev) =>
                              e.target.checked ? [...prev, param.key] : prev.filter((k) => k !== param.key)
                            )
                          }
                        />
                        <span className="truncate" title={param.description}>{param.label}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setShowAdapterPanel(false)} className="btn-secondary">Cancel</button>
                <button type="submit" disabled={savingAdapter || supportedParams.length === 0} className="btn-primary">
                  {savingAdapter ? "Saving..." : "Save Adapter Schema"}
                </button>
              </div>
            </form>
          )}

          {/* Read-Only Integration Notice */}
          {profile?.is_read_only && (
            <div className="panel-card p-4 border-[#E6A23C]/50 bg-[#E6A23C]/10 text-xs flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-2.5">
                <Lock className="h-4 w-4 text-[#C5821A] shrink-0 mt-0.5" />
                <div>
                  <strong className="text-[#75452F] dark:text-[#E9A36B]">READ-ONLY Strategy Integration</strong>
                  <p className="text-[var(--text-muted)] mt-0.5">
                    This strategy does not expose a writable runtime config endpoint. VIGIL will generate verified configuration exports you can download and apply safely—never fake writes.
                  </p>
                </div>
              </div>
              {rec && (
                <button onClick={handleExportJson} className="btn-secondary text-xs">
                  <Download className="h-3.5 w-3.5" /> Download JSON Config
                </button>
              )}
            </div>
          )}

          {/* Refusal Warning when data insufficient/stale */}
          {rec?.refusal_reason && (
            <div className="panel-card p-5 border-[#D94B43]/40 bg-[#D94B43]/8 flex items-start gap-3 text-xs">
              <AlertTriangle className="h-5 w-5 text-[#D94B43] shrink-0 mt-0.5" />
              <div>
                <div className="font-bold text-[#D94B43] text-sm">
                  High-Confidence Tuning Refused ({rec.confidence_level})
                </div>
                <p className="text-[var(--text-primary)] mt-1">{rec.refusal_reason}</p>
              </div>
            </div>
          )}

          {/* Main Comparison View */}
          {!rec ? (
            <div className="panel-card p-8 text-center space-y-3">
              <ShieldCheck className="h-10 w-10 text-[#C66A32] mx-auto" />
              <div className="text-base font-bold text-[#75452F] dark:text-[#E9A36B]">
                Ready to tune {tunerState.strategy.name}
              </div>
              <p className="text-xs text-[var(--text-muted)] max-w-lg mx-auto">
                Click <strong>Improve my settings</strong> above to inspect current position limits, drawdown guardrails, volatility scaling, and historical replay impact.
              </p>
            </div>
          ) : (
            <div className="space-y-5">
              {/* Recommendation Header & Actions */}
              <div className="panel-card p-5 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-bold text-[#75452F] dark:text-[#E9A36B]">
                      Current Configuration vs. VIGIL Recommendation
                    </h2>
                    <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B]">
                      {rec.status} · Confidence: {rec.confidence_level}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-muted)] mt-1">{rec.explanation_summary}</p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {canApply && (
                    <>
                      <button
                        onClick={() => setConfirmApplyOpen(true)}
                        disabled={applying}
                        className="btn-primary text-xs px-4 py-2"
                      >
                        <Check className="h-3.5 w-3.5" /> Apply approved settings
                      </button>
                      <button onClick={handleReject} className="btn-secondary text-xs px-3 py-2">
                        <X className="h-3.5 w-3.5" /> Reject
                      </button>
                    </>
                  )}
                  <button onClick={handleExportJson} className="btn-secondary text-xs px-3 py-2">
                    <Download className="h-3.5 w-3.5" /> Export JSON
                  </button>
                </div>
              </div>

              {/* Proposed Parameter Changes Cards */}
              {changes.length === 0 ? (
                <div className="panel-card p-6 text-xs text-[#27865B] font-medium flex items-center gap-2.5">
                  <Check className="h-4 w-4 shrink-0" />
                  Current risk configuration already matches recommended bounds for this strategy&apos;s evidence.
                </div>
              ) : (
                <div className="space-y-3">
                  {changes.map((ch) => {
                    const techOpen = Boolean(expandedTech[ch.parameter]);
                    return (
                      <div key={ch.parameter} className="panel-card p-5 space-y-3 text-xs">
                        <div className="flex flex-wrap items-start justify-between gap-4">
                          <div className="space-y-1 max-w-2xl">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-bold text-sm text-[#75452F] dark:text-[#E9A36B]">{ch.label}</span>
                              <span className="px-2 py-0.5 rounded-full bg-[var(--bg-subtle)] text-[10px] font-semibold uppercase text-[var(--text-muted)]">
                                {ch.category.replace("_", " ")}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                                  ch.confidence === "HIGH"
                                    ? "bg-[#27865B]/12 text-[#27865B]"
                                    : "bg-[#E6A23C]/15 text-[#9C650C] dark:text-[#E6A23C]"
                                }`}
                              >
                                {ch.confidence} Confidence
                              </span>
                              {ch.requires_special_approval && (
                                <span className="px-2 py-0.5 rounded-full bg-[#C66A32]/12 text-[#C66A32] text-[10px] font-semibold">
                                  Explicit Approval
                                </span>
                              )}
                            </div>
                            <p className="text-[var(--text-primary)]">{ch.reason}</p>
                          </div>

                          <div className="flex items-center gap-4 shrink-0">
                            <div className="text-right">
                              <div className="text-[10px] uppercase text-[var(--text-muted)]">Current</div>
                              <div className="font-mono font-semibold text-sm text-[var(--text-muted)]">
                                {String(ch.current_value)} {ch.unit !== "flag" ? ch.unit : ""}
                              </div>
                            </div>
                            <div className="text-[#C66A32] font-bold">→</div>
                            <div className="text-right">
                              <div className="text-[10px] uppercase text-[#C66A32]">Proposed</div>
                              <div className="font-mono font-bold text-base text-[#C66A32]">
                                {String(ch.proposed_value)} {ch.unit !== "flag" ? ch.unit : ""}
                              </div>
                            </div>
                            {ch.pct_change !== null && (
                              <span
                                className={`px-2.5 py-1 rounded-lg font-mono font-bold text-xs ${
                                  ch.pct_change < 0
                                    ? "bg-[#E6A23C]/15 text-[#9C650C] dark:text-[#E6A23C]"
                                    : "bg-[#27865B]/15 text-[#27865B]"
                                }`}
                              >
                                {ch.pct_change > 0 ? `+${ch.pct_change}%` : `${ch.pct_change}%`}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-[var(--border-subtle)]">
                          <div className="subtle-surface p-3">
                            <div className="text-[10px] font-bold uppercase text-[#27865B] mb-0.5">Expected Risk Effect</div>
                            <div>{ch.expected_risk_effect}</div>
                          </div>
                          <div className="subtle-surface p-3">
                            <div className="text-[10px] font-bold uppercase text-[#C5821A] mb-0.5">Trade-off / Possible Downside</div>
                            <div>{ch.possible_downside}</div>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                          <div className="flex flex-wrap gap-1.5">
                            {Object.entries(ch.supporting_metrics || {}).map(([mk, mv]) => (
                              <span key={mk} className="px-2 py-0.5 rounded bg-[var(--bg-subtle)] font-mono text-[10px] text-[var(--text-muted)]">
                                {mk}: <strong>{String(mv)}</strong>
                              </span>
                            ))}
                          </div>
                          <button
                            type="button"
                            onClick={() => setExpandedTech((prev) => ({ ...prev, [ch.parameter]: !prev[ch.parameter] }))}
                            className="text-[11px] font-semibold text-[#C66A32] hover:underline flex items-center gap-1"
                          >
                            View technical details {techOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                          </button>
                        </div>

                        {techOpen && (
                          <div className="subtle-surface p-3 font-mono text-[11px] text-[var(--text-muted)]">
                            <div>Parameter Key: <strong>{ch.parameter}</strong> | Absolute Delta: {String(ch.abs_change)} | Data Quality: {ch.data_quality}</div>
                            <div className="mt-1">Rule Derivation: {ch.technical_details}</div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* What changes if I apply this? + Historical Replay Comparison */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                <div className="panel-card p-5 space-y-3 text-xs">
                  <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                    What changes if I apply this?
                  </h2>
                  <div>
                    <div className="font-semibold text-[var(--text-primary)] mb-1">Restrictions Enforced</div>
                    <ul className="list-disc pl-4 space-y-1 text-[var(--text-muted)]">
                      {(whatChanges.restricts || []).map((item: string, i: number) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <div className="font-semibold text-[var(--text-primary)] mb-1">Risks Addressed</div>
                    <ul className="list-disc pl-4 space-y-1 text-[var(--text-muted)]">
                      {(whatChanges.risks_addressed || []).map((item: string, i: number) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <div className="font-semibold text-[var(--text-primary)] mb-1">Opportunity & Sizing Trade-offs</div>
                    <ul className="list-disc pl-4 space-y-1 text-[var(--text-muted)]">
                      {(whatChanges.opportunity_tradeoffs || []).map((item: string, i: number) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                  {whatChanges.profitability_disclaimer && (
                    <div className="subtle-surface p-2.5 text-[11px] text-[var(--text-muted)]">
                      {whatChanges.profitability_disclaimer}
                    </div>
                  )}
                </div>

                <div className="panel-card p-5 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-1.5">
                      <History className="h-4 w-4 text-[#C66A32]" /> Baseline vs. Proposed Historical Replay
                    </h2>
                    <span className="px-2 py-0.5 rounded bg-[#E6A23C]/15 text-[#9C650C] dark:text-[#E6A23C] font-mono text-[10px] font-semibold">
                      HISTORICAL SIMULATION
                    </span>
                  </div>
                  {replay?.status === "COMPLETED" ? (
                    <>
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-[var(--border-subtle)] text-left text-[var(--text-muted)]">
                            <th className="py-1.5">Replay Metric ({replay.eval_trades_count} OOS trades)</th>
                            <th className="py-1.5 font-mono">Baseline Config</th>
                            <th className="py-1.5 font-mono text-[#C66A32]">Proposed Config</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--border-subtle)] font-mono">
                          <tr>
                            <td className="py-1.5 font-sans">Max Drawdown</td>
                            <td>{replay.baseline.max_drawdown_pct}%</td>
                            <td className="font-bold text-[#27865B]">{replay.proposed.max_drawdown_pct}%</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Average Exposure</td>
                            <td>{replay.baseline.total_exposure_pct}%</td>
                            <td className="font-bold">{replay.proposed.total_exposure_pct}%</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Max Position Size</td>
                            <td>{replay.baseline.max_position_size_pct}%</td>
                            <td>{replay.proposed.max_position_size_pct}%</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Volatility-Adj Exposure</td>
                            <td>{replay.baseline.volatility_adjusted_exposure}</td>
                            <td>{replay.proposed.volatility_adjusted_exposure}</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Loss-Limit Breaches</td>
                            <td>{replay.baseline.loss_limit_breaches}</td>
                            <td className="font-bold">{replay.proposed.loss_limit_breaches}</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Trading Interruptions</td>
                            <td>{replay.baseline.trading_interruptions}</td>
                            <td>{replay.proposed.trading_interruptions}</td>
                          </tr>
                          <tr>
                            <td className="py-1.5 font-sans">Constrained Trades</td>
                            <td>{replay.baseline.constrained_positions}</td>
                            <td>{replay.proposed.constrained_positions}</td>
                          </tr>
                        </tbody>
                      </table>
                      <div className="subtle-surface p-2.5 text-[11px] text-[var(--text-muted)]">{replay.disclaimer}</div>
                    </>
                  ) : (
                    <div className="text-[var(--text-muted)] py-6 text-center">
                      {replay?.note || "Historical replay comparison unavailable."}
                    </div>
                  )}
                </div>
              </div>

              {/* Full Registered Schema View Toggle */}
              <div className="panel-card p-4 text-xs">
                <button
                  type="button"
                  onClick={() => setShowAllParams((v) => !v)}
                  className="font-semibold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-1.5"
                >
                  Inspect Full Active Risk Configuration ({Object.keys(profile?.current_config || {}).length} parameters)
                  {showAllParams ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                </button>
                {showAllParams && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mt-3">
                    {Object.entries(profile?.current_config || {}).map(([k, v]) => (
                      <div key={k} className="subtle-surface px-3 py-2 flex justify-between items-center font-mono text-[11px]">
                        <span className="text-[var(--text-muted)] truncate pr-2">{k}</span>
                        <strong className="text-[var(--text-primary)]">{String(v)}</strong>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Immutable Configuration Version History & Rollback */}
          <div className="panel-card p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
                Immutable Configuration Version History & Rollback
              </h2>
              <span className="text-[11px] font-mono text-[var(--text-muted)]">
                Current Active Version: <strong>v{profile?.config_version}</strong>
              </span>
            </div>
            {versions.length === 0 ? (
              <div className="text-[var(--text-muted)]">No configuration versions persisted yet.</div>
            ) : (
              <div className="space-y-2">
                {versions.map((ver: any) => {
                  const isCurrent = ver.version_number === profile?.config_version && ver.application_status === "VERIFIED";
                  const canRestore =
                    !profile?.is_read_only &&
                    ver.version_number !== profile?.config_version &&
                    ver.application_status === "VERIFIED";
                  return (
                    <div key={ver.id} className="subtle-surface p-3.5 flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-bold text-[#C66A32]">v{ver.version_number}</span>
                          <span className="px-2 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)] font-mono text-[10px]">
                            {ver.event_kind}
                          </span>
                          <span
                            className={`font-semibold text-[11px] ${
                              ver.application_status === "VERIFIED"
                                ? "text-[#27865B]"
                                : ver.application_status === "FAILED" || ver.application_status === "RECONCILED"
                                ? "text-[#D94B43]"
                                : "text-[#E6A23C]"
                            }`}
                          >
                            {ver.application_status}
                          </span>
                          {isCurrent && (
                            <span className="px-2 py-0.5 rounded-full bg-[#27865B]/12 text-[#27865B] text-[10px] font-bold">
                              ACTIVE
                            </span>
                          )}
                          <span className="text-[var(--text-muted)]">{ver.note}</span>
                        </div>
                        <div className="text-[11px] font-mono text-[var(--text-muted)] mt-1">
                          {ver.created_at.slice(0, 19)}Z · Adapter: {ver.adapter_type} · Changed fields:{" "}
                          {(ver.changed_fields || []).length}
                        </div>
                      </div>

                      {canRestore && (
                        <button
                          onClick={() => setConfirmRollbackVer(ver.version_number)}
                          className="btn-secondary px-3 py-1.5 text-xs"
                        >
                          <RotateCcw className="h-3.5 w-3.5" /> Restore v{ver.version_number}
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}

      {/* Confirmation Dialogs */}
      <ConfirmDialog
        open={confirmApplyOpen}
        title={`Apply Approved Risk Settings to ${tunerState?.strategy?.name || "Strategy"}?`}
        description={`Applying ${changes.length} validated risk-parameter change(s) updates configuration from v${profile?.config_version} to v${(profile?.config_version || 1) + 1} via ${profile?.adapter_type} (${profile?.environment}). Strategy entry/exit signals are untouched.`}
        confirmLabel="Apply approved settings"
        onCancel={() => setConfirmApplyOpen(false)}
        onConfirm={handleApplyConfirmed}
      />

      <ConfirmDialog
        open={confirmRollbackVer !== null}
        title={`Restore Configuration v${confirmRollbackVer}?`}
        description={`This creates a new immutable version (v${(profile?.config_version || 1) + 1}) restoring the verified risk settings captured at v${confirmRollbackVer} without erasing version history.`}
        confirmLabel={`Restore v${confirmRollbackVer}`}
        tone="primary"
        onCancel={() => setConfirmRollbackVer(null)}
        onConfirm={handleRollbackConfirmed}
      />
    </div>
  );
};

