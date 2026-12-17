import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Dna,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { v2Request } from "../api/client";
import { OnboardingWizard } from "../components/OnboardingWizard";
import { EmptyState, KpiCard, SkeletonBlock, useToast } from "../components/ui/VigilUI";
import { useAuth } from "../context/AuthContext";

export const OverviewV2Page: React.FC = () => {
  const { user } = useAuth();
  const { pushToast } = useToast();
  const [deltaStatus, setDeltaStatus] = useState<any>(null);
  const [positionsData, setPositionsData] = useState<any>(null);
  const [dnaData, setDnaData] = useState<any>(null);
  const [impact, setImpact] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const [st, dna, imp] = await Promise.all([
        v2Request("/delta/status"),
        v2Request("/trade-dna/summary?period=30d"),
        v2Request("/business-impact"),
      ]);
      setDeltaStatus(st);
      setDnaData(dna);
      setImpact(imp);
      if (st?.connected) {
        try {
          const pos = await v2Request("/positions");
          setPositionsData(pos);
        } catch {
          setPositionsData(null);
        }
      } else {
        setPositionsData(null);
      }
    } catch (e: any) {
      setErr(e?.message || "Failed loading VIGIL Overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleQuickSync = async () => {
    setSyncing(true);
    try {
      await v2Request("/trade-dna/sync", { method: "POST", body: JSON.stringify({}) });
      pushToast("Sync Complete", "Trade DNA fills & insights refreshed.", "success");
      await loadAll();
    } catch (e: any) {
      pushToast("Sync Failed", e?.message || "Could not sync Delta fills.", "error");
    } finally {
      setSyncing(false);
    }
  };

  if (loading && !deltaStatus) {
    return (
      <div className="space-y-6">
        <SkeletonBlock lines={3} />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <SkeletonBlock lines={2} />
          <SkeletonBlock lines={2} />
          <SkeletonBlock lines={2} />
          <SkeletonBlock lines={2} />
        </div>
      </div>
    );
  }

  const positions: any[] = positionsData?.positions || [];
  const unprotected = positions.filter((p) => p.protection_status !== "PROTECTED");
  const dnaSummary = dnaData?.summary || {};
  const insights: any[] = dnaData?.insights || [];
  const measured = impact?.measured_product_usage || {};

  return (
    <div className="space-y-6">
      <OnboardingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCompleted={loadAll}
      />

      {/* Focused Trader Header + Primary Protect Action */}
      <div className="panel-card p-6 bg-gradient-to-br from-[var(--bg-surface)] via-[var(--bg-surface)] to-[#E9A36B]/10">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full font-semibold ${
                  deltaStatus?.connected
                    ? "bg-[#27865B]/12 text-[#27865B]"
                    : "bg-[#E6A23C]/15 text-[#9B6615] dark:text-[#E9A36B]"
                }`}
              >
                {deltaStatus?.connected ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <AlertTriangle className="h-3.5 w-3.5" />
                )}
                {deltaStatus?.connected ? `Connected · ${deltaStatus.environment}` : "Delta Not Connected"}
              </span>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-semibold bg-[#C66A32]/12 text-[#C66A32]">
                {deltaStatus?.dry_run_default !== false ? "DRY-RUN DEFAULT" : deltaStatus?.environment?.toUpperCase()}
              </span>
              <span className="inline-flex items-center gap-1 text-[var(--text-muted)]">
                <Clock className="h-3.5 w-3.5" />
                {positionsData?.refreshed_at
                  ? `Snapshot ${new Date(positionsData.refreshed_at).toLocaleTimeString()}`
                  : deltaStatus?.last_verified_at
                  ? `Verified ${new Date(deltaStatus.last_verified_at).toLocaleTimeString()}`
                  : "Awaiting sync"}
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-[var(--text-heading)]">
              Welcome back, {user?.full_name?.split(" ")[0] || "Trader"}
            </h1>
            <p className="text-sm text-[var(--text-muted)]">
              Trade Intelligence &amp; Adaptive Position Protection on Delta Exchange — zero external exchange infrastructure required.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {!deltaStatus?.connected ? (
              <button onClick={() => setWizardOpen(true)} className="btn-primary flex items-center gap-2">
                Connect Delta Account <ArrowRight className="h-4 w-4" />
              </button>
            ) : (
              <>
                <button
                  onClick={handleQuickSync}
                  disabled={syncing}
                  className="btn-secondary flex items-center gap-2 text-xs"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
                  {syncing ? "Syncing Fills..." : "Sync Trade DNA"}
                </button>
                <Link
                  to="/position-guard"
                  className="btn-primary flex items-center gap-2 shadow-md"
                >
                  <ShieldCheck className="h-4 w-4" />
                  Protect Position {unprotected.length > 0 ? `(${unprotected.length} Unprotected)` : ""}
                </Link>
              </>
            )}
          </div>
        </div>
      </div>

      {err && (
        <div className="p-4 rounded-xl bg-[#D94B43]/10 border border-[#D94B43]/30 text-sm text-[#D94B43]">
          {err}
        </div>
      )}

      {/* Focused 4-Metric Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard
          label="Open Delta Positions"
          value={positions.length}
          subtext={deltaStatus?.connected ? `${positions.length - unprotected.length} bracketed` : "Connect account to fetch"}
          icon={<TrendingUp className="h-5 w-5" />}
          tone={positions.length > 0 ? "brand" : "default"}
        />
        <KpiCard
          label="Unprotected Exposure"
          value={unprotected.length}
          subtext={unprotected.length > 0 ? "Missing active SL/TP bracket" : "All open positions covered"}
          icon={<ShieldAlert className="h-5 w-5" />}
          tone={unprotected.length > 0 ? "critical" : "healthy"}
        />
        <KpiCard
          label="Trade DNA Net P&L (30d)"
          value={
            dnaSummary.execution_count
              ? `${dnaSummary.net_realized_pnl >= 0 ? "+" : ""}$${Number(dnaSummary.net_realized_pnl || 0).toFixed(2)}`
              : "—"
          }
          subtext={`${dnaSummary.execution_count || 0} fills · Fees $${Number(dnaSummary.total_commissions || 0).toFixed(2)}`}
          icon={<Dna className="h-5 w-5" />}
          tone={
            !dnaSummary.execution_count
              ? "default"
              : dnaSummary.net_realized_pnl >= 0
              ? "healthy"
              : "warning"
          }
        />
        <KpiCard
          label="Brackets Submitted"
          value={Number(measured.live_or_testnet_brackets_confirmed || 0) + Number(measured.dry_run_brackets_validated || 0)}
          subtext={`${measured.live_or_testnet_brackets_confirmed || 0} exchange · ${measured.dry_run_brackets_validated || 0} dry-run`}
          icon={<ShieldCheck className="h-5 w-5" />}
          tone="brand"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Immediate Position Guard Attention Queue */}
        <div className="panel-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-bold text-[var(--text-heading)]">Open Positions Requiring Attention</h2>
              <p className="text-xs text-[var(--text-muted)]">Click any position to calculate or edit a whole-position bracket.</p>
            </div>
            <Link to="/position-guard" className="text-xs font-semibold text-[#C66A32] hover:underline">
              Open Guard →
            </Link>
          </div>

          {!deltaStatus?.connected ? (
            <EmptyState
              title="No Delta Exchange account linked"
              description="Complete the 2-minute onboarding wizard to pull live positions and execution history."
              action={
                <button onClick={() => setWizardOpen(true)} className="btn-primary text-xs">
                  Start Connection Onboarding
                </button>
              }
            />
          ) : positions.length === 0 ? (
            <EmptyState
              title="No open margined positions"
              description="Your connected Delta account currently has zero open positions. You can still configure connection settings or review Trade DNA."
            />
          ) : (
            <div className="space-y-2.5">
              {positions.slice(0, 5).map((p) => (
                <Link
                  key={p.snapshot_id}
                  to={`/position-guard?symbol=${encodeURIComponent(p.symbol)}`}
                  className="flex items-center justify-between p-3.5 rounded-xl border border-[var(--border-subtle)] hover:border-[#C66A32]/50 hover:bg-[var(--bg-hover)] transition-all"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-sm text-[var(--text-primary)]">{p.symbol}</span>
                      <span
                        className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${
                          p.direction === "LONG"
                            ? "bg-[#27865B]/12 text-[#27865B]"
                            : "bg-[#D94B43]/12 text-[#D94B43]"
                        }`}
                      >
                        {p.direction} · {p.size}
                      </span>
                    </div>
                    <div className="text-xs text-[var(--text-muted)] tabular-nums mt-1">
                      Entry {p.entry_price} · Mark {p.mark_price} · uPnL{" "}
                      <span className={p.unrealized_pnl >= 0 ? "text-[#27865B]" : "text-[#D94B43]"}>
                        {p.unrealized_pnl >= 0 ? "+" : ""}${Number(p.unrealized_pnl).toFixed(2)}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`text-xs font-semibold px-3 py-1.5 rounded-lg ${
                      p.protection_status === "PROTECTED"
                        ? "bg-[#27865B]/12 text-[#27865B]"
                        : "bg-[#C66A32] text-white"
                    }`}
                  >
                    {p.protection_status === "PROTECTED" ? "Protected" : "Protect"}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>

        {/* Compact Top Trade DNA Insights */}
        <div className="panel-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-bold text-[var(--text-heading)]">Top Trade DNA Insights</h2>
              <p className="text-xs text-[var(--text-muted)]">Evidence-backed patterns from your imported Delta fills.</p>
            </div>
            <Link to="/trade-dna" className="text-xs font-semibold text-[#C66A32] hover:underline">
              Explore Trade DNA →
            </Link>
          </div>

          {insights.length === 0 ? (
            <EmptyState
              title="No execution insights yet"
              description="Sync your Delta Exchange fills via GET /v2/fills to inspect maker/taker costs, streaks, and instrument P&L."
            />
          ) : (
            <div className="space-y-2.5">
              {insights.slice(0, 3).map((ins, i) => (
                <div
                  key={`${ins.insight_code}-${i}`}
                  className="p-3.5 rounded-xl subtle-surface border border-[var(--border-subtle)] space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-sm text-[var(--text-primary)]">{ins.title}</span>
                    <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-[#C66A32]/12 text-[#C66A32]">
                      {ins.confidence} CONFIDENCE
                    </span>
                  </div>
                  <p className="text-xs text-[var(--text-muted)]">{ins.observation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Zero-Delta-Infrastructure Business Value Strip */}
      <div className="panel-card p-5">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 mb-3">
          <h2 className="text-sm font-bold text-[var(--text-heading)]">
            Delta Exchange Business Impact (Measured Account Telemetry)
          </h2>
          <Link to="/activity" className="text-xs font-semibold text-[#C66A32] hover:underline">
            View Full Activity &amp; Business Impact →
          </Link>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {(impact?.delta_value_proposition || []).map((item: any, idx: number) => (
            <div key={idx} className="subtle-surface p-3.5 rounded-xl border border-[var(--border-subtle)]">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[var(--text-muted)]">{item.metric_label}</span>
                <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-[var(--bg-hover)] text-[var(--text-heading)]">
                  {item.basis}
                </span>
              </div>
              <div className="text-lg font-bold tabular-nums text-[var(--text-primary)] mt-1">{item.value}</div>
              <div className="text-[11px] text-[var(--text-muted)]">{item.pillar}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

