import React, { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  CandlestickChart,
  Check,
  KeyRound,
  Moon,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  X,
  Zap,
} from "lucide-react";
import { apiRequest } from "../api/client";
import { ConfirmDialog, KpiCard, useToast } from "../components/ui/VigilUI";

export const DeltaExchangePage: React.FC = () => {
  const { pushToast } = useToast();
  const [deltaEnv, setDeltaEnv] = useState<"india_live" | "india_testnet" | "global_live">("india_live");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [dryRun, setDryRun] = useState(true);
  const [statusData, setStatusData] = useState<any>(null);
  const [syncError, setSyncError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);

  // Market Watchlist
  const [underlying, setUnderlying] = useState("BTC");
  const [markets, setMarkets] = useState<any>(null);
  const [marketError, setMarketError] = useState<string | null>(null);
  const [orderbook, setOrderbook] = useState<{ buy: any[]; sell: any[]; symbol?: string } | null>(null);

  // Interactive Overnight Risk Guard
  const [guardSymbol, setGuardSymbol] = useState("BTCUSD");
  const [positionSize, setPositionSize] = useState(250);
  const [entryPrice, setEntryPrice] = useState<string>("");
  const [leverage, setLeverage] = useState(10);
  const [maxLossLimit, setMaxLossLimit] = useState(300);
  const [volScenario, setVolScenario] = useState<"live" | "macro_event" | "high_vol_spike">("macro_event");
  const [riskTolerance, setRiskTolerance] = useState<"conservative" | "balanced" | "aggressive">("balanced");
  const [guardResult, setGuardResult] = useState<any>(null);
  const [guardLoading, setGuardLoading] = useState(false);

  // Risk Action Approval Workflow
  const [orderHistory, setOrderHistory] = useState<{ proposals: any[]; executions: any[] }>({
    proposals: [],
    executions: [],
  });
  const [confirmApproval, setConfirmApproval] = useState<any | null>(null);

  const loadStatusAndHistory = async () => {
    const [st, hist] = await Promise.all([
      apiRequest("/delta/status").catch(() => null),
      apiRequest("/delta/orders/history").catch(() => ({ proposals: [], executions: [] })),
    ]);
    if (st) {
      setStatusData(st);
      setDeltaEnv(st.delta_env || "india_live");
      if (typeof st.dry_run === "boolean") setDryRun(st.dry_run);
    }
    setOrderHistory(hist);
  };

  const loadMarkets = async (force = false) => {
    setMarketError(null);
    try {
      const m = await apiRequest(`/delta/markets?delta_env=${deltaEnv}&underlying=${underlying}&force_refresh=${force}`);
      setMarkets(m);
      if (m.perpetuals?.length && !guardSymbol) {
        setGuardSymbol(m.perpetuals[0].symbol);
      }
    } catch (err: any) {
      setMarketError(err?.message || "Unable to fetch Delta Exchange market data.");
    }
  };

  useEffect(() => {
    loadStatusAndHistory();
  }, []);

  useEffect(() => {
    loadMarkets(false);
    const timer = setInterval(() => loadMarkets(true), 12000);
    return () => clearInterval(timer);
  }, [deltaEnv, underlying]);

  // Dynamic Overnight Risk Guard recalculation
  useEffect(() => {
    if (!guardSymbol) return;
    const t = setTimeout(async () => {
      setGuardLoading(true);
      try {
        const res = await apiRequest("/delta/overnight-guard", {
          method: "POST",
          body: JSON.stringify({
            delta_env: deltaEnv,
            symbol: guardSymbol,
            position_size: Number(positionSize) || 0,
            entry_price: entryPrice ? Number(entryPrice) : null,
            leverage: Number(leverage) || 10,
            max_overnight_loss_usd: Number(maxLossLimit) || 100,
            volatility_scenario: volScenario,
            risk_tolerance: riskTolerance,
          }),
        });
        setGuardResult(res);
        apiRequest<{ buy: any[]; sell: any[]; symbol?: string }>(`/delta/public/orderbook/${encodeURIComponent(guardSymbol)}`)
          .then((ob) => setOrderbook(ob))
          .catch(() => null);
      } catch {
        // ignore transient error while typing
      } finally {
        setGuardLoading(false);
      }
    }, 240);
    return () => clearTimeout(t);
  }, [deltaEnv, guardSymbol, positionSize, entryPrice, leverage, maxLossLimit, volScenario, riskTolerance]);

  const handleVerifySync = async (e: React.FormEvent) => {
    e.preventDefault();
    setSyncing(true);
    setSyncError(null);
    try {
      const res = await apiRequest("/delta/sync", {
        method: "POST",
        body: JSON.stringify({
          delta_env: deltaEnv,
          api_key: apiKey || null,
          api_secret: apiSecret || null,
          dry_run: dryRun,
        }),
      });
      setStatusData(res);
      setApiKey("");
      setApiSecret("");
      pushToast(
        "Delta Exchange Synced",
        res.connection_status === "AUTHENTICATED"
          ? `Connected to ${deltaEnv} (${res.positions.length} positions).`
          : "Public market feed synced.",
        "success"
      );
    } catch (err: any) {
      setSyncError(err?.message || "Delta Exchange verification failed.");
      pushToast("Delta Sync Error", err?.message || "Authentication failed.", "error");
    } finally {
      setSyncing(false);
    }
  };

  const handleProposeAction = async () => {
    if (!guardResult?.proposed_order) return;
    const po = guardResult.proposed_order;
    const created = await apiRequest("/delta/orders/propose", {
      method: "POST",
      body: JSON.stringify({
        delta_env: deltaEnv,
        ...po,
      }),
    });
    pushToast("Risk Action Proposed", `${created.recommended_action} queued for explicit approval.`, "info");
    await loadStatusAndHistory();
  };

  const handleApproveProposal = async (proposal: any) => {
    try {
      const res = await apiRequest(`/delta/orders/${proposal.id}/approve`, {
        method: "POST",
        body: JSON.stringify({
          dry_run: dryRun,
          note: dryRun ? "Approved in Signed Dry-Run mode" : "Approved for Live Delta submission",
        }),
      });
      pushToast(
        res.status === "EXECUTED_LIVE" ? "Order Submitted to Delta API" : "Dry-Run Order Validated",
        `${res.side.toUpperCase()} ${res.size}x ${res.symbol} (${res.status})`,
        "success"
      );
      setConfirmApproval(null);
      await loadStatusAndHistory();
    } catch (err: any) {
      pushToast("Execution Error", err?.message || "Failed to execute proposal.", "error");
      setConfirmApproval(null);
    }
  };

  const handleRejectProposal = async (id: string) => {
    await apiRequest(`/delta/orders/${id}/reject`, { method: "POST" });
    pushToast("Proposal Rejected", "No order was submitted.", "info");
    await loadStatusAndHistory();
  };

  const fmtUsd = (val: number | undefined | null) =>
    Number(val ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const allInstruments = [...(markets?.perpetuals || []), ...(markets?.options || [])];
  const varChartData = guardResult
    ? [
        {
          name: "Est. 12h VaR",
          value: Number(guardResult.estimated_var_95_usd ?? 0),
          fill: guardResult.risk_status === "CRITICAL_BREACH" ? "#D94B43" : "#E6A23C",
        },
        {
          name: "Loss Limit",
          value: Number(guardResult.effective_limit_usd ?? 0),
          fill: "#75452F",
        },
        {
          name: "Post-Hedge VaR",
          value: Number(guardResult.post_hedge_var_usd ?? 0),
          fill: "#27865B",
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      {/* Header + Dry-Run Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
            <CandlestickChart className="h-6 w-6 text-[#C66A32]" /> Delta Exchange & Overnight Risk Guard
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Secure backend-signed Delta v2 connectivity, live position sync, interactive VaR simulation, and gated hedge execution
          </p>
        </div>

        <span
          className={`px-3.5 py-1.5 rounded-full text-xs font-bold border ${
            dryRun
              ? "bg-[#E9A36B]/20 border-[#C66A32]/40 text-[#75452F] dark:text-[#E9A36B]"
              : "bg-[#D94B43]/15 border-[#D94B43]/40 text-[#D94B43]"
          }`}
        >
          {dryRun ? "DRY-RUN MODE ACTIVE (Zero Live Orders Sent)" : "LIVE API EXECUTION ENABLED (Confirmation Required)"}
        </span>
      </div>

      {/* API Connection & Credentials Card */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <form onSubmit={handleVerifySync} className="panel-card p-5 lg:col-span-5 space-y-4 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-[#C66A32]" /> Delta API Credential Vault
            </h2>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                statusData?.connection_status === "AUTHENTICATED"
                  ? "bg-[#27865B]/12 text-[#27865B]"
                  : statusData?.connection_status === "ERROR"
                  ? "bg-[#D94B43]/12 text-[#D94B43]"
                  : "bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B]"
              }`}
            >
              {statusData?.connection_status || "PUBLIC_ONLY"}
            </span>
          </div>

          <div>
            <label className="block text-[var(--text-muted)] mb-1">Environment</label>
            <select
              value={deltaEnv}
              onChange={(e) => setDeltaEnv(e.target.value as typeof deltaEnv)}
              className="input-dark text-xs"
            >
              <option value="india_live">Delta India Live (api.india.delta.exchange)</option>
              <option value="india_testnet">Delta India Testnet (cdn-ind.testnet.deltaex.org)</option>
              <option value="global_live">Delta Global Live (api.delta.exchange)</option>
            </select>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[var(--text-muted)] mb-1">
                API Key {statusData?.api_key_masked ? `(${statusData.api_key_masked})` : ""}
              </label>
              <input
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="Stored server-side only"
                className="input-dark text-xs"
              />
            </div>
            <div>
              <label className="block text-[var(--text-muted)] mb-1">API Secret</label>
              <input
                type="password"
                value={apiSecret}
                onChange={(e) => setApiSecret(e.target.value)}
                placeholder="Never exposed to browser"
                className="input-dark text-xs"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="flex items-center gap-2 font-medium text-[var(--text-primary)] cursor-pointer">
              <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
              Keep Dry-Run Mode Enabled
            </label>
            <button type="submit" disabled={syncing} className="btn-primary">
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "Verifying..." : "Verify & Sync"}
            </button>
          </div>

          {syncError && (
            <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] p-3 rounded-xl space-y-1">
              <div>{syncError}</div>
              <div className="text-[11px] text-[var(--text-muted)]">
                Public Delta India market data, L2 order book, candles, and Overnight Risk Guard continue operating without private API authentication.
              </div>
            </div>
          )}

          <div className="subtle-surface p-3 space-y-1 text-[11px] text-[var(--text-muted)]">
            <div className="flex justify-between">
              <span>Market Data Feed</span>
              <span className={markets?.market_status === "CONNECTED" ? "text-[#27865B] font-semibold" : "text-[#E6A23C] font-semibold"}>
                {markets?.market_status || "CONNECTING"} {markets?.latency_ms ? `(${markets.latency_ms}ms)` : ""}
              </span>
            </div>
            <div className="flex justify-between">
              <span>Last Successful Sync</span>
              <span className="font-mono">{statusData?.last_sync_at ? new Date(statusData.last_sync_at).toLocaleTimeString() : "Public Feed Only"}</span>
            </div>
          </div>
        </form>

        {/* Live Account Balances, Open Positions & Instruments */}
        <div className="panel-card p-5 lg:col-span-7 space-y-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B]">
              Account Telemetry & Live Instruments
            </h2>
            <div className="flex items-center gap-2">
              <select
                value={underlying}
                onChange={(e) => setUnderlying(e.target.value)}
                className="input-dark w-24 py-1 text-xs"
              >
                <option value="BTC">BTC</option>
                <option value="ETH">ETH</option>
                <option value="SOL">SOL</option>
              </select>
              <button onClick={() => loadMarkets(true)} className="btn-secondary py-1 px-2.5 text-xs">
                <RefreshCw className="h-3 w-3" /> Refresh
              </button>
            </div>
          </div>

          {marketError && (
            <div className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] p-2.5 rounded-xl">
              {marketError}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="subtle-surface p-3.5 space-y-2">
              <div className="font-semibold text-[#75452F] dark:text-[#E9A36B]">
                Live Open Positions ({(statusData?.positions || []).length})
              </div>
              {(statusData?.positions || []).length === 0 ? (
                <div className="text-[var(--text-muted)]">
                  {statusData?.connection_status === "AUTHENTICATED"
                    ? "No open margined positions on this Delta account."
                    : "Enter API Key & Secret to load live account balances and positions."}
                </div>
              ) : (
                <div className="space-y-1.5 max-h-36 overflow-y-auto">
                  {statusData.positions.map((p: any) => (
                    <div key={p.symbol} className="flex items-center justify-between bg-[var(--bg-surface)] px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)]">
                      <div>
                        <span className="font-mono font-bold">{p.symbol}</span>{" "}
                        <span className={p.direction === "LONG" ? "text-[#27865B] font-semibold" : "text-[#D94B43] font-semibold"}>
                          {p.direction} {p.size}x
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setGuardSymbol(p.symbol);
                          setPositionSize(p.size);
                          setEntryPrice(String(p.entry_price));
                        }}
                        className="text-[11px] font-semibold text-[#C66A32] hover:underline"
                      >
                        Load in Guard →
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {(statusData?.balances || []).length > 0 && (
                <div className="pt-2 border-t border-[var(--border-subtle)] space-y-1">
                  <div className="font-semibold text-[var(--text-muted)]">Balances</div>
                  {statusData.balances.slice(0, 4).map((b: any) => (
                    <div key={b.asset_symbol} className="flex justify-between font-mono text-[11px]">
                      <span>{b.asset_symbol}</span>
                      <span>Avail: {Number(b.available_balance).toFixed(4)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="subtle-surface p-3.5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="font-semibold text-[#75452F] dark:text-[#E9A36B]">
                  Live Delta Instruments ({markets?.total_instruments ?? 0})
                </div>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#27865B]/12 text-[#27865B]">
                  Keyless Public API
                </span>
              </div>
              {orderbook && (orderbook.buy?.length > 0 || orderbook.sell?.length > 0) && (
                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono bg-[var(--bg-surface)] px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)]">
                  <div className="text-[#27865B]">
                    Best Bid: ${fmtUsd(Number(orderbook.buy?.[0]?.price || 0))}
                  </div>
                  <div className="text-[#D94B43] text-right">
                    Best Ask: ${fmtUsd(Number(orderbook.sell?.[0]?.price || 0))}
                  </div>
                </div>
              )}
              <div className="space-y-1.5 max-h-44 overflow-y-auto">
                {allInstruments.slice(0, 12).map((inst: any) => (
                  <div key={inst.symbol} className="flex items-center justify-between bg-[var(--bg-surface)] px-2.5 py-1.5 rounded-lg border border-[var(--border-subtle)]">
                    <span className="font-mono font-semibold">{inst.symbol}</span>
                    <span className="font-mono text-[#C66A32] font-semibold">
                      ${Number(inst.mark_price).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Interactive Overnight Risk Guard */}
      <div className="panel-card p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <Moon className="h-5 w-5 text-[#C66A32]" /> Interactive Overnight Risk Guard
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Uses live Delta market prices & 72h candle volatility against hypothetical or loaded position inputs
            </p>
          </div>
          <span className="px-3 py-1 rounded-full bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B] text-[11px] font-semibold">
            {guardResult?.data_source || "LIVE DELTA MARKET"} · Hypothetical Scenario Inputs
          </span>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-5 space-y-3 text-xs">
            <div>
              <label className="block text-[var(--text-muted)] mb-1">Instrument</label>
              <select
                value={guardSymbol}
                onChange={(e) => setGuardSymbol(e.target.value)}
                className="input-dark w-full font-mono text-xs"
              >
                {allInstruments.length === 0 && <option value="BTCUSD">BTCUSD</option>}
                {allInstruments.map((inst: any) => (
                  <option key={inst.symbol} value={inst.symbol}>
                    {inst.symbol} (${fmtUsd(inst.mark_price)})
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Position Size (+L / -S)</label>
                <input
                  type="number"
                  value={positionSize}
                  onChange={(e) => setPositionSize(Number(e.target.value))}
                  className="input-dark font-mono text-xs"
                />
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Entry Price (optional)</label>
                <input
                  type="number"
                  value={entryPrice}
                  onChange={(e) => setEntryPrice(e.target.value)}
                  placeholder="Live mark"
                  className="input-dark font-mono text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Leverage (x)</label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={leverage}
                  onChange={(e) => setLeverage(Number(e.target.value))}
                  className="input-dark font-mono text-xs"
                />
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Max Overnight Loss ($)</label>
                <input
                  type="number"
                  min={25}
                  step={50}
                  value={maxLossLimit}
                  onChange={(e) => setMaxLossLimit(Math.max(25, Number(e.target.value)))}
                  className="input-dark font-mono text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2 gap-3">
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Volatility Scenario</label>
                <select
                  value={volScenario}
                  onChange={(e) => setVolScenario(e.target.value as any)}
                  className="input-dark w-full text-xs"
                >
                  <option value="live">Live Volatility</option>
                  <option value="macro_event">Macro Event Night (1.65x)</option>
                  <option value="high_vol_spike">Vol Spike Shock (1.45x)</option>
                </select>
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Risk Tolerance</label>
                <select
                  value={riskTolerance}
                  onChange={(e) => setRiskTolerance(e.target.value as any)}
                  className="input-dark w-full text-xs"
                >
                  <option value="conservative">Conservative (0.75x)</option>
                  <option value="balanced">Balanced (1.0x)</option>
                  <option value="aggressive">Aggressive (1.25x)</option>
                </select>
              </div>
            </div>
          </div>

          <div className="lg:col-span-7 space-y-4">
            {guardResult ? (
              <>
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
                  <KpiCard
                    label="Notional Exposure"
                    value={`$${fmtUsd(guardResult.notional_exposure_usd)}`}
                    subtext={`${guardResult.direction} @ $${fmtUsd(guardResult.mark_price)}`}
                  />
                  <KpiCard
                    label="Est. Overnight VaR"
                    value={`$${fmtUsd(guardResult.estimated_var_95_usd)}`}
                    tone={guardResult.risk_status === "CRITICAL_BREACH" ? "critical" : "healthy"}
                    subtext={`Effective limit: $${fmtUsd(guardResult.effective_limit_usd)}`}
                  />
                  <KpiCard
                    label="Post-Hedge VaR"
                    value={`$${fmtUsd(guardResult.post_hedge_var_usd)}`}
                    tone="healthy"
                    subtext={`72h RV: ${guardResult.realized_vol_pct}%`}
                  />
                  <KpiCard
                    label="Hedge Quantity"
                    value={`${guardResult.hedge_quantity} cts`}
                    tone="brand"
                    subtext={
                      guardResult.implied_vol_pct !== null && guardResult.implied_vol_pct !== undefined
                        ? `Option IV: ${guardResult.implied_vol_pct}%`
                        : "Option IV: N/A (Perp)"
                    }
                  />
                  <KpiCard
                    label="Recommended Action"
                    value={guardResult.recommended_action}
                    tone={guardResult.risk_status === "CRITICAL_BREACH" ? "critical" : guardResult.risk_status === "WARNING" ? "warning" : "healthy"}
                    subtext={guardLoading ? "Recalculating..." : String(guardResult.risk_status || "").replace(/_/g, " ")}
                  />
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="subtle-surface p-4">
                    <div className="text-xs font-semibold text-[#75452F] dark:text-[#E9A36B] mb-1">
                      12h Overnight VaR vs. Risk Limit ($)
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)] mb-2 tabular-nums">
                      Directional exposure: ${fmtUsd(guardResult.directional_exposure_usd)} → ${fmtUsd(guardResult.post_intervention_exposure_usd)}
                    </div>
                    <div className="h-44">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={varChartData} margin={{ top: 8, right: 8, left: 0, bottom: 4 }}>
                          <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                          <XAxis dataKey="name" interval={0} stroke="var(--chart-axis)" fontSize={11} />
                          <YAxis stroke="var(--chart-axis)" fontSize={10} />
                          <Tooltip
                            formatter={(val: any) => [`$${fmtUsd(Number(val))}`, "USD"]}
                            contentStyle={{ backgroundColor: "var(--tooltip-bg)", borderColor: "var(--tooltip-border)", borderRadius: 12, fontSize: 11 }}
                          />
                          <Bar dataKey="value" radius={[8, 8, 0, 0]}>
                            {varChartData.map((entry) => (
                              <Cell key={entry.name} fill={entry.fill} />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="subtle-surface p-4 flex flex-col justify-between gap-3 text-xs">
                    {guardResult.proposed_order ? (
                      <>
                        <div className="space-y-1.5">
                          <div className="font-bold text-[#D94B43] flex items-center gap-1.5">
                            <ShieldAlert className="h-4 w-4" />
                            Action Recommended: {guardResult.proposed_order.recommended_action}
                          </div>
                          <div className="font-mono font-semibold text-[var(--text-primary)]">
                            {guardResult.proposed_order.side.toUpperCase()} {guardResult.proposed_order.size}x{" "}
                            {guardResult.proposed_order.symbol} @ ${guardResult.proposed_order.limit_price}
                          </div>
                          <p className="text-[var(--text-muted)]">{guardResult.proposed_order.position_impact}</p>
                        </div>
                        <button type="button" onClick={handleProposeAction} className="btn-primary w-full">
                          <Zap className="h-3.5 w-3.5" /> Queue Proposed Order for Approval
                        </button>
                      </>
                    ) : (
                      <div className="flex flex-col items-center justify-center h-full text-center gap-2 py-4">
                        <ShieldCheck className="h-8 w-8 text-[#27865B]" />
                        <div className="font-semibold text-[#27865B]">Within Overnight Risk Limit</div>
                        <p className="text-[var(--text-muted)]">
                          No hedge order required. Raise position size or select Macro Event Night to test breach protection.
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <div className="text-xs text-[var(--text-muted)]">Loading live Delta market inputs...</div>
            )}
          </div>
        </div>
      </div>

      {/* Risk Action Approval Queue & Delta Order History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="panel-card p-5 space-y-3 text-xs">
          <h3 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B]">
            Risk Action Approval Workflow ({orderHistory.proposals.length})
          </h3>
          {orderHistory.proposals.length === 0 ? (
            <div className="text-[var(--text-muted)] py-4">
              Trigger an overnight risk breach above and queue a proposed hedge order to test the approval workflow.
            </div>
          ) : (
            <div className="space-y-2.5">
              {orderHistory.proposals.map((p) => (
                <div key={p.id} className="subtle-surface p-3.5 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-[#C66A32]">{p.recommended_action}: {p.side.toUpperCase()} {p.size}x {p.symbol}</span>
                    <span className="font-mono font-semibold text-[var(--text-primary)]">{p.status}</span>
                  </div>
                  <div className="text-[var(--text-muted)]">{p.triggered_risk} · {p.position_impact}</div>
                  {p.status === "PENDING_APPROVAL" && (
                    <div className="flex gap-2 pt-1">
                      <button onClick={() => setConfirmApproval(p)} className="btn-primary px-3 py-1.5 text-xs">
                        <Check className="h-3.5 w-3.5" /> {dryRun ? "Approve (Dry-Run)" : "Approve & Submit Live"}
                      </button>
                      <button onClick={() => handleRejectProposal(p.id)} className="btn-secondary px-3 py-1.5 text-xs">
                        <X className="h-3.5 w-3.5" /> Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="panel-card p-5 space-y-3 text-xs">
          <h3 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B]">
            Delta Order Execution Log ({orderHistory.executions.length})
          </h3>
          {orderHistory.executions.length === 0 ? (
            <div className="text-[var(--text-muted)] py-4">
              No Delta orders executed yet. Approved orders appear here with Delta&apos;s verified response.
            </div>
          ) : (
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {orderHistory.executions.map((ex) => (
                <div key={ex.id} className="subtle-surface p-3 space-y-1 font-mono text-[11px]">
                  <div className="flex justify-between">
                    <span className="font-bold text-[#27865B]">{ex.status}</span>
                    <span className="text-[var(--text-muted)]">{ex.execution_response?.timestamp?.slice(0, 19)}</span>
                  </div>
                  <div>{ex.side.toUpperCase()} {ex.size}x {ex.symbol} @ ${ex.limit_price}</div>
                  <div className="text-[var(--text-muted)] truncate">
                    {JSON.stringify(ex.execution_response)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmApproval)}
        title={dryRun ? "Confirm Signed Dry-Run Order?" : "Confirm LIVE Delta Exchange Order?"}
        description={
          confirmApproval
            ? `${confirmApproval.recommended_action}: ${confirmApproval.side.toUpperCase()} ${confirmApproval.size}x ${confirmApproval.symbol} @ $${confirmApproval.limit_price}. ${
                dryRun
                  ? "Dry-Run Mode is ON — payload will be validated against live Delta tick sizes without submitting a real order."
                  : "Dry-Run Mode is OFF — this will submit a real signed order to Delta Exchange."
              }`
            : ""
        }
        confirmLabel={dryRun ? "Validate Dry-Run Order" : "Submit Live Order"}
        tone={dryRun ? "primary" : "danger"}
        onCancel={() => setConfirmApproval(null)}
        onConfirm={() => confirmApproval && handleApproveProposal(confirmApproval)}
      />
    </div>
  );
};

