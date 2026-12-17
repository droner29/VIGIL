import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { v2Request } from "../api/client";
import { EmptyState, SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const PositionGuardPage: React.FC = () => {
  const { pushToast } = useToast();
  const [searchParams] = useSearchParams();
  const preselectedSymbol = searchParams.get("symbol");

  const [connStatus, setConnStatus] = useState<any>(null);
  const [positionsResp, setPositionsResp] = useState<any>(null);
  const [guardStatus, setGuardStatus] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedPos, setSelectedPos] = useState<any>(null);

  // Risk & Bracket Review Inputs (preserved cleanly across errors)
  const [maxLossUsd, setMaxLossUsd] = useState("250");
  const [riskPreference, setRiskPreference] = useState<"conservative" | "balanced" | "aggressive">("balanced");
  const [triggerMethod, setTriggerMethod] = useState<"mark_price" | "last_traded_price" | "spot_price">("mark_price");
  const [stopOrderType, setStopOrderType] = useState<"market_order" | "limit_order">("market_order");
  const [customStop, setCustomStop] = useState<string>("");
  const [customTp, setCustomTp] = useState<string>("");
  const [wholePosAck, setWholePosAck] = useState(false);
  const [dryRunMode, setDryRunMode] = useState(true);
  const [confirmProdLive, setConfirmProdLive] = useState(false);

  const [preview, setPreview] = useState<any>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [submitBusy, setSubmitBusy] = useState(false);
  const [submitResult, setSubmitResult] = useState<any>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const [ageTick, setAgeTick] = useState(0);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setErrMsg(null);
    try {
      const [st, pos, gs] = await Promise.all([
        v2Request("/delta/status"),
        v2Request("/positions"),
        v2Request("/guard/status"),
      ]);
      setConnStatus(st);
      setPositionsResp(pos);
      setGuardStatus(gs);
      setDryRunMode(st?.dry_run_default !== false);
      setAgeTick(0);

      const list: any[] = pos?.positions || [];
      if (list.length > 0) {
        const match = preselectedSymbol ? list.find((p) => p.symbol === preselectedSymbol) : null;
        setSelectedPos((prev: any) => match || (prev && list.find((p) => p.symbol === prev.symbol)) || list[0]);
      } else {
        setSelectedPos(null);
      }
    } catch (e: any) {
      setErrMsg(e?.message || "Failed loading Position Guard workspace.");
    } finally {
      setLoading(false);
    }
  }, [preselectedSymbol]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  // Freshness ticker every second so traders never mistake stale snapshots for live values
  useEffect(() => {
    const id = setInterval(() => setAgeTick((t) => t + 1), 1000);
    return () => clearInterval(id);
  }, []);

  const runPreview = useCallback(
    async (pos: any) => {
      if (!pos) return;
      setPreviewBusy(true);
      setErrMsg(null);
      try {
        const res = await v2Request("/guard/preview", {
          method: "POST",
          body: JSON.stringify({
            environment: connStatus?.environment || "india_testnet",
            product_id: pos.product_id,
            symbol: pos.symbol,
            direction: pos.direction,
            size: pos.size,
            entry_price: pos.entry_price,
            reference_price: pos.mark_price,
            max_acceptable_loss_usd: maxLossUsd || "250",
            risk_preference: riskPreference,
            trigger_method: triggerMethod,
            stop_order_type: stopOrderType,
            take_profit_order_type: "limit_order",
            custom_stop_trigger: customStop.trim() ? customStop.trim() : null,
            custom_take_profit_trigger: customTp.trim() ? customTp.trim() : null,
          }),
        });
        setPreview(res);
      } catch (e: any) {
        setErrMsg(e?.message || "Failed calculating protection preview.");
      } finally {
        setPreviewBusy(false);
      }
    },
    [connStatus?.environment, maxLossUsd, riskPreference, triggerMethod, stopOrderType, customStop, customTp]
  );

  useEffect(() => {
    if (selectedPos) {
      runPreview(selectedPos);
    }
  }, [selectedPos, runPreview]);

  const handleSelectPosition = (pos: any) => {
    setSelectedPos(pos);
    setCustomStop("");
    setCustomTp("");
    setWholePosAck(false);
    setSubmitResult(null);
    setErrMsg(null);
  };

  const handleSubmitBracket = async () => {
    if (!selectedPos || !preview || !preview.is_valid) return;
    setSubmitBusy(true);
    setErrMsg(null);
    try {
      const existingBracketId = selectedPos.existing_bracket_order_id;
      if (existingBracketId) {
        const res = await v2Request(`/guard/brackets/edit-${selectedPos.product_id}`, {
          method: "PUT",
          body: JSON.stringify({
            exchange_order_id: Number(existingBracketId),
            product_id: selectedPos.product_id,
            symbol: selectedPos.symbol,
            expected_direction: selectedPos.direction,
            stop_trigger_price: preview.stop_trigger_price,
            take_profit_trigger_price: preview.take_profit_trigger_price,
            stop_order_type: stopOrderType,
            take_profit_order_type: "limit_order",
            stop_limit_price: preview.stop_limit_price,
            take_profit_limit_price: preview.take_profit_limit_price,
            trigger_method: triggerMethod,
            dry_run: dryRunMode,
            confirm_production_live: confirmProdLive,
          }),
        });
        setSubmitResult(res);
        pushToast("Bracket Updated", `${selectedPos.symbol} bracket update (${res.mode}) recorded.`, "success");
      } else {
        const res = await v2Request("/guard/brackets", {
          method: "POST",
          body: JSON.stringify({
            environment: connStatus?.environment || "india_testnet",
            preview_id: preview.preview_id,
            product_id: selectedPos.product_id,
            symbol: selectedPos.symbol,
            expected_direction: selectedPos.direction,
            expected_size: selectedPos.size,
            stop_trigger_price: preview.stop_trigger_price,
            take_profit_trigger_price: preview.take_profit_trigger_price,
            stop_order_type: stopOrderType,
            take_profit_order_type: "limit_order",
            stop_limit_price: preview.stop_limit_price,
            take_profit_limit_price: preview.take_profit_limit_price,
            trigger_method: triggerMethod,
            whole_position_ack: wholePosAck,
            dry_run: dryRunMode,
            confirm_production_live: confirmProdLive,
            snapshot_at: selectedPos.snapshot_at,
          }),
        });
        setSubmitResult(res);
        pushToast(
          dryRunMode ? "Dry-Run Bracket Validated" : "Bracket Confirmed on Delta",
          `${selectedPos.symbol} protection processed cleanly.`,
          "success"
        );
      }
      const gs = await v2Request("/guard/status");
      setGuardStatus(gs);
    } catch (e: any) {
      setErrMsg(e?.message || "Bracket submission failed. Form inputs preserved so you can adjust cleanly.");
      pushToast("Bracket Request Blocked", e?.message || "Check risk levels or refresh position.", "error");
    } finally {
      setSubmitBusy(false);
    }
  };

  const positions: any[] = positionsResp?.positions || [];
  const staleLimit = Number(positionsResp?.stale_threshold_seconds || 15);
  const isSnapshotStale = positionsResp?.refreshed_at ? ageTick > staleLimit : false;
  const isProdBlocked = connStatus?.environment === "india_live" && !guardStatus?.allow_production_orders && !dryRunMode;

  // Compute price ladder positions (%)
  const ladderBounds = () => {
    if (!preview) return null;
    const vals = [
      Number(preview.stop_trigger_price),
      Number(preview.entry_price),
      Number(preview.reference_price),
      Number(preview.take_profit_trigger_price),
    ].filter((v) => Number.isFinite(v) && v > 0);
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const span = Math.max(1e-6, max - min);
    const pct = (v: number) => Math.max(4, Math.min(96, ((v - min) / span) * 100));
    return {
      stopPct: pct(Number(preview.stop_trigger_price)),
      entryPct: pct(Number(preview.entry_price)),
      refPct: pct(Number(preview.reference_price)),
      tpPct: pct(Number(preview.take_profit_trigger_price)),
    };
  };
  const ladder = ladderBounds();

  return (
    <div className="space-y-6">
      {/* Header + Freshness Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[var(--text-heading)] flex items-center gap-2">
            <ShieldCheck className="h-6 w-6 text-[#C66A32]" /> Adaptive Position Guard
          </h1>
          <p className="text-sm text-[var(--text-muted)]">
            Configure whole-position Stop-Loss &amp; Take-Profit brackets (<code className="text-xs">POST / PUT /v2/orders/bracket</code>) with live tick validation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 border ${
              isSnapshotStale
                ? "bg-[#E6A23C]/15 border-[#E6A23C]/40 text-[#9B6615]"
                : "subtle-surface border-[var(--border-subtle)] text-[var(--text-muted)]"
            }`}
          >
            <Clock className="h-3.5 w-3.5" />
            {positionsResp?.refreshed_at
              ? `Snapshot age: ${ageTick}s ${isSnapshotStale ? `(STALE >${staleLimit}s — Refresh)` : "· Live"}`
              : "Not fetched yet"}
          </div>
          <button
            onClick={loadWorkspace}
            disabled={loading}
            className="btn-secondary text-xs flex items-center gap-1.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Live Positions
          </button>
        </div>
      </div>

      {errMsg && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-[#D94B43]/10 border border-[#D94B43]/30 text-sm text-[#D94B43] flex items-start gap-2.5"
        >
          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
          <div>{errMsg}</div>
        </div>
      )}

      {loading && positions.length === 0 ? (
        <SkeletonBlock lines={6} />
      ) : !connStatus?.connected ? (
        <div className="panel-card p-6">
          <EmptyState
            title="Connect Delta Exchange to monitor open positions"
            description="Position Guard retrieves real open margined positions from Delta Exchange. Go to Settings or Overview to complete connection onboarding."
          />
        </div>
      ) : positions.length === 0 ? (
        <div className="panel-card p-6">
          <EmptyState
            title="No Open Positions Found"
            description={`Connected to ${connStatus.environment} (${connStatus.api_key_masked || "Verified"}). Open positions will appear here as soon as they exist on Delta Exchange.`}
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Left: Readable Open Positions List */}
          <div className="xl:col-span-5 space-y-3">
            <div className="panel-card p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-[var(--text-heading)]">
                  Open Positions ({positions.length})
                </h2>
                <span className="text-[11px] font-mono text-[var(--text-muted)]">
                  {connStatus.environment}
                </span>
              </div>

              <div className="space-y-2.5">
                {positions.map((pos) => {
                  const active = selectedPos?.symbol === pos.symbol;
                  const isProt = pos.protection_status === "PROTECTED";
                  return (
                    <div
                      key={pos.snapshot_id}
                      onClick={() => handleSelectPosition(pos)}
                      className={`p-4 rounded-xl border cursor-pointer transition-all ${
                        active
                          ? "border-[#C66A32] bg-[#C66A32]/8 shadow-sm"
                          : "border-[var(--border-subtle)] hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-base text-[var(--text-primary)]">{pos.symbol}</span>
                          <span
                            className={`text-[11px] font-bold px-2 py-0.5 rounded-full ${
                              pos.direction === "LONG"
                                ? "bg-[#27865B]/15 text-[#27865B]"
                                : "bg-[#D94B43]/15 text-[#D94B43]"
                            }`}
                          >
                            {pos.direction} · {pos.size}
                          </span>
                        </div>
                        <span
                          className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full flex items-center gap-1 ${
                            isProt
                              ? "bg-[#27865B]/15 text-[#27865B]"
                              : "bg-[#D94B43]/15 text-[#D94B43]"
                          }`}
                        >
                          {isProt ? <ShieldCheck className="h-3 w-3" /> : <ShieldAlert className="h-3 w-3" />}
                          {isProt ? "PROTECTED" : "UNPROTECTED"}
                        </span>
                      </div>

                      <div className="grid grid-cols-3 gap-2 mt-3 text-xs tabular-nums">
                        <div>
                          <div className="text-[10px] text-[var(--text-muted)]">Entry</div>
                          <div className="font-semibold">{pos.entry_price}</div>
                        </div>
                        <div>
                          <div className="text-[10px] text-[var(--text-muted)]">Current Mark</div>
                          <div className="font-semibold">{pos.mark_price}</div>
                        </div>
                        <div>
                          <div className="text-[10px] text-[var(--text-muted)]">uPnL / Margin</div>
                          <div className={pos.unrealized_pnl >= 0 ? "text-[#27865B] font-semibold" : "text-[#D94B43] font-semibold"}>
                            {pos.unrealized_pnl >= 0 ? "+" : ""}${Number(pos.unrealized_pnl).toFixed(2)}
                          </div>
                        </div>
                      </div>

                      <div className="mt-3 pt-2.5 border-t border-[var(--border-subtle)] flex items-center justify-between">
                        <span className="text-[11px] text-[var(--text-muted)]">
                          Tick {pos.tick_size} · Exposure ${Number(pos.notional_exposure_usd).toLocaleString()}
                        </span>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleSelectPosition(pos);
                          }}
                          className="text-xs font-bold text-[#C66A32] hover:underline"
                        >
                          {isProt ? "Edit Bracket →" : "Protect this position →"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Right: Inline Protection Review & Confirmation */}
          <div className="xl:col-span-7 space-y-4">
            {selectedPos && (
              <div className="panel-card p-5 space-y-5">
                {/* Sticky Instrument Context */}
                <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[var(--border-subtle)]">
                  <div>
                    <div className="text-[11px] font-bold uppercase tracking-wider text-[#C66A32]">
                      {selectedPos.existing_bracket_order_id ? "Edit Existing Bracket (PUT /v2/orders/bracket)" : "Protection Review (POST /v2/orders/bracket)"}
                    </div>
                    <h2 className="text-xl font-bold text-[var(--text-primary)]">
                      {selectedPos.symbol} · {selectedPos.direction} {selectedPos.size} Contracts
                    </h2>
                  </div>
                  <div className="text-right tabular-nums">
                    <div className="text-xs text-[var(--text-muted)]">Live Reference Mark</div>
                    <div className="text-lg font-bold text-[var(--text-primary)]">{selectedPos.mark_price}</div>
                  </div>
                </div>

                {/* Visual Position Diagram */}
                {ladder && preview && (
                  <div className="subtle-surface p-4 rounded-xl border border-[var(--border-subtle)] space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold text-[var(--text-heading)]">
                      <span>Visual Price Ladder</span>
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">
                        R:R {preview.risk_reward_ratio}x · Vol {preview.volatility_pct}%
                      </span>
                    </div>
                    <div className="relative h-8 bg-[var(--bg-surface)] rounded-full border border-[var(--border-subtle)]">
                      <div
                        title={`Stop Trigger: ${preview.stop_trigger_price}`}
                        style={{ left: `${ladder.stopPct}%` }}
                        className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[#D94B43] ring-4 ring-[#D94B43]/20"
                      />
                      <div
                        title={`Entry: ${preview.entry_price}`}
                        style={{ left: `${ladder.entryPct}%` }}
                        className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full bg-[#75452F]"
                      />
                      <div
                        title={`Mark Price: ${preview.reference_price}`}
                        style={{ left: `${ladder.refPct}%` }}
                        className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[#C66A32] ring-4 ring-[#C66A32]/20"
                      />
                      <div
                        title={`Take Profit: ${preview.take_profit_trigger_price}`}
                        style={{ left: `${ladder.tpPct}%` }}
                        className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-[#27865B] ring-4 ring-[#27865B]/20"
                      />
                    </div>
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] tabular-nums">
                      <div>
                        <span className="inline-block w-2 h-2 rounded-full bg-[#D94B43] mr-1" />
                        Stop: <strong>{preview.stop_trigger_price}</strong>
                      </div>
                      <div>
                        <span className="inline-block w-2 h-2 rounded-full bg-[#75452F] mr-1" />
                        Entry: <strong>{preview.entry_price}</strong>
                      </div>
                      <div>
                        <span className="inline-block w-2 h-2 rounded-full bg-[#C66A32] mr-1" />
                        Mark: <strong>{preview.reference_price}</strong>
                      </div>
                      <div>
                        <span className="inline-block w-2 h-2 rounded-full bg-[#27865B] mr-1" />
                        Target: <strong>{preview.take_profit_trigger_price}</strong>
                      </div>
                    </div>
                  </div>
                )}

                {/* Adjustable Inputs Without Navigating Away */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">Max Acceptable Loss ($)</label>
                    <input
                      type="number"
                      min="1"
                      step="10"
                      value={maxLossUsd}
                      onChange={(e) => setMaxLossUsd(e.target.value)}
                      className="input-dark w-full tabular-nums"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">Risk Tolerance</label>
                    <select
                      value={riskPreference}
                      onChange={(e) => setRiskPreference(e.target.value as any)}
                      className="input-dark w-full"
                    >
                      <option value="conservative">Conservative (Tighter Stop)</option>
                      <option value="balanced">Balanced (Volatility / ATR Fit)</option>
                      <option value="aggressive">Aggressive (Wider Room)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">Trigger Reference Method</label>
                    <select
                      value={triggerMethod}
                      onChange={(e) => setTriggerMethod(e.target.value as any)}
                      className="input-dark w-full"
                    >
                      <option value="mark_price">Mark Price (Recommended vs wicks)</option>
                      <option value="last_traded_price">Last Traded Price</option>
                      <option value="spot_price">Spot Price</option>
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">Stop Order Execution Type</label>
                    <select
                      value={stopOrderType}
                      onChange={(e) => setStopOrderType(e.target.value as any)}
                      className="input-dark w-full"
                    >
                      <option value="market_order">Stop-Market (Prioritizes Exit Fill)</option>
                      <option value="limit_order">Stop-Limit (Caps Slippage, Fill Not Guaranteed)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">
                      Override Stop Trigger (optional · tick {selectedPos.tick_size})
                    </label>
                    <input
                      type="text"
                      value={customStop}
                      onChange={(e) => setCustomStop(e.target.value)}
                      placeholder={preview?.stop_trigger_price || "Auto"}
                      className="input-dark w-full tabular-nums font-mono"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-[var(--text-heading)] mb-1">
                      Override Take-Profit Trigger (optional)
                    </label>
                    <input
                      type="text"
                      value={customTp}
                      onChange={(e) => setCustomTp(e.target.value)}
                      placeholder={preview?.take_profit_trigger_price || "Auto"}
                      className="input-dark w-full tabular-nums font-mono"
                    />
                  </div>
                </div>

                {/* Impact Summary */}
                {preview && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs tabular-nums">
                    <div className="subtle-surface p-3 rounded-xl border border-[var(--border-subtle)]">
                      <div className="text-[var(--text-muted)]">Est. Loss at Stop</div>
                      <div className="text-base font-bold text-[#D94B43]">-${preview.potential_loss_usd}</div>
                    </div>
                    <div className="subtle-surface p-3 rounded-xl border border-[var(--border-subtle)]">
                      <div className="text-[var(--text-muted)]">Est. Reward at TP</div>
                      <div className="text-base font-bold text-[#27865B]">+${preview.potential_reward_usd}</div>
                    </div>
                    <div className="subtle-surface p-3 rounded-xl border border-[var(--border-subtle)]">
                      <div className="text-[var(--text-muted)]">Risk / Reward</div>
                      <div className="text-base font-bold text-[var(--text-primary)]">{preview.risk_reward_ratio}x</div>
                    </div>
                    <div className="subtle-surface p-3 rounded-xl border border-[var(--border-subtle)]">
                      <div className="text-[var(--text-muted)]">Notional Exposure</div>
                      <div className="text-base font-bold text-[var(--text-primary)]">${preview.notional_exposure_usd}</div>
                    </div>
                  </div>
                )}

                {preview?.validation_errors?.length > 0 && (
                  <div className="p-3 rounded-xl bg-[#D94B43]/12 border border-[#D94B43]/30 text-xs text-[#D94B43] space-y-1">
                    {preview.validation_errors.map((e: string, i: number) => (
                      <div key={i}>• {e}</div>
                    ))}
                  </div>
                )}

                {/* Mandatory Whole-Position & Slippage Disclosures */}
                <div className="p-3.5 rounded-xl bg-[#E6A23C]/12 border border-[#E6A23C]/35 text-xs space-y-1.5 text-[var(--text-primary)]">
                  <div className="font-bold text-[#9B6615] dark:text-[#E9A36B] flex items-center gap-1.5">
                    <AlertTriangle className="h-4 w-4 shrink-0" /> Critical Delta Bracket Order Disclosures
                  </div>
                  <p>• <strong>Whole-position action:</strong> This bracket closes the <strong>entire open position</strong> ({selectedPos.size} {selectedPos.symbol}). Delta permits only one active bracket per open contract.</p>
                  <p>• <strong>Slippage notice:</strong> Trigger prices do not guarantee execution at that exact price under rapid market gaps or low book liquidity.</p>
                </div>

                {/* Final Confirmation Summary */}
                <div className="p-4 rounded-xl border-2 border-[#C66A32]/35 bg-[var(--bg-subtle)] space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-[#C66A32]">
                      Explicit Order Review Summary
                    </span>
                    <label className="flex items-center gap-2 text-xs font-semibold cursor-pointer">
                      <input
                        type="checkbox"
                        checked={dryRunMode}
                        onChange={(e) => setDryRunMode(e.target.checked)}
                        className="accent-[#C66A32]"
                      />
                      Signed Dry-Run Mode (Safe Validation)
                    </label>
                  </div>

                  {preview && (
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs tabular-nums">
                      <div>Instrument: <strong>{selectedPos.symbol}</strong></div>
                      <div>Direction: <strong>{selectedPos.direction}</strong></div>
                      <div>Trigger Ref: <strong>{triggerMethod}</strong></div>
                      <div>Stop Trigger: <strong>{preview.stop_trigger_price} ({stopOrderType})</strong></div>
                      {preview.stop_limit_price && <div>Stop Limit: <strong>{preview.stop_limit_price}</strong></div>}
                      <div>Take-Profit: <strong>{preview.take_profit_trigger_price} (limit)</strong></div>
                    </div>
                  )}

                  {!selectedPos.existing_bracket_order_id && (
                    <label className="flex items-start gap-2 text-xs cursor-pointer">
                      <input
                        type="checkbox"
                        checked={wholePosAck}
                        onChange={(e) => setWholePosAck(e.target.checked)}
                        className="mt-0.5 accent-[#C66A32]"
                      />
                      <span>
                        I confirm this bracket closes <strong>100% of my open {selectedPos.symbol} position</strong> and I accept stop trigger slippage rules.
                      </span>
                    </label>
                  )}

                  {connStatus?.environment === "india_live" && !dryRunMode && (
                    <label className="flex items-start gap-2 text-xs text-[#D94B43] font-semibold cursor-pointer">
                      <input
                        type="checkbox"
                        checked={confirmProdLive}
                        onChange={(e) => setConfirmProdLive(e.target.checked)}
                        className="mt-0.5 accent-[#D94B43]"
                      />
                      <span>
                        Explicit Production Confirmation: Transmit real order to India Live Production (subject to server policy).
                      </span>
                    </label>
                  )}

                  {isProdBlocked && (
                    <div className="text-xs text-[#D94B43] font-semibold">
                      Live Production submission is disabled by server policy (<code>VIGIL_ALLOW_PRODUCTION_ORDERS=false</code>). Enable Dry-Run or switch to India Testnet.
                    </div>
                  )}

                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      disabled={
                        submitBusy ||
                        previewBusy ||
                        !preview?.is_valid ||
                        isProdBlocked ||
                        (!selectedPos.existing_bracket_order_id && !wholePosAck)
                      }
                      onClick={handleSubmitBracket}
                      className="btn-primary text-xs px-5 py-2.5"
                    >
                      {submitBusy
                        ? "Submitting & Verifying..."
                        : dryRunMode
                        ? selectedPos.existing_bracket_order_id
                          ? "Validate Dry-Run Bracket Update"
                          : "Validate Dry-Run Whole-Position Bracket"
                        : selectedPos.existing_bracket_order_id
                        ? `Submit Bracket Update (${connStatus?.environment})`
                        : `Submit Whole-Position Bracket (${connStatus?.environment})`}
                    </button>
                  </div>
                </div>

                {/* Actual Exchange / Dry-Run Response Confirmation */}
                {submitResult && (
                  <div className="p-4 rounded-xl bg-[#27865B]/10 border border-[#27865B]/35 text-xs space-y-2">
                    <div className="font-bold text-[#27865B] flex items-center gap-1.5">
                      <CheckCircle2 className="h-4 w-4" />
                      {submitResult?.bracket?.execution_mode === "DRY_RUN" || submitResult?.mode === "DRY_RUN"
                        ? "Signed Dry-Run Validated (No Live Order Sent)"
                        : "Confirmed by Delta Exchange API"}
                    </div>
                    <pre className="p-2.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)] overflow-x-auto text-[11px] font-mono">
                      {JSON.stringify(submitResult, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

