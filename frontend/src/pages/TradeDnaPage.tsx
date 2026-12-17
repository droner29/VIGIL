import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Dna,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { v2Request } from "../api/client";
import { EmptyState, KpiCard, SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const TradeDnaPage: React.FC = () => {
  const { pushToast } = useToast();
  const [period, setPeriod] = useState<"7d" | "30d" | "90d" | "all">("30d");
  const [symbolFilter, setSymbolFilter] = useState<string>("ALL");
  const [contractFilter, setContractFilter] = useState<string>("ALL");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const params = new URLSearchParams({ period });
      if (symbolFilter !== "ALL") params.set("symbol", symbolFilter);
      if (contractFilter !== "ALL") params.set("contract_type", contractFilter);
      const res = await v2Request(`/trade-dna/summary?${params.toString()}`);
      setData(res);
    } catch (e: any) {
      setErr(e?.message || "Failed loading Trade DNA summary.");
    } finally {
      setLoading(false);
    }
  }, [period, symbolFilter, contractFilter]);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const handleSync = async (fullResync = false) => {
    setSyncing(true);
    setErr(null);
    try {
      const res = await v2Request("/trade-dna/sync", {
        method: "POST",
        body: JSON.stringify({ full_resync: fullResync }),
      });
      pushToast(
        "Fills Synchronized",
        `Inserted ${res?.sync?.inserted_fills ?? 0} fills (${res?.sync?.duplicates_skipped ?? 0} duplicates skipped).`,
        "success"
      );
      await loadSummary();
    } catch (e: any) {
      setErr(e?.message || "Sync failed. Verify your Delta Exchange API connection.");
      pushToast("Sync Error", e?.message || "Failed syncing fills.", "error");
    } finally {
      setSyncing(false);
    }
  };

  const resetFilters = () => {
    setPeriod("30d");
    setSymbolFilter("ALL");
    setContractFilter("ALL");
  };

  const summary = data?.summary || {};
  const syncStatus = data?.sync_status || {};
  const insights: any[] = data?.insights || [];
  const instruments: any[] = data?.instrument_breakdown || [];
  const recentFills: any[] = data?.recent_fills || [];

  return (
    <div className="space-y-6">
      {/* Header & Sync Bar */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[var(--text-heading)] flex items-center gap-2">
            <Dna className="h-6 w-6 text-[#C66A32]" /> Trade DNA
          </h1>
          <p className="text-sm text-[var(--text-muted)]">
            Execution intelligence powered by <code className="text-xs bg-[var(--bg-hover)] px-1.5 py-0.5 rounded">GET /v2/fills</code>{" "}
            and decimal-safe FIFO contract accounting.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="text-xs text-[var(--text-muted)] px-3 py-1.5 rounded-lg subtle-surface border border-[var(--border-subtle)]">
            Sync: <strong>{syncStatus.status || "NEVER_SYNCED"}</strong>{" "}
            {syncStatus.last_sync_at ? `· ${new Date(syncStatus.last_sync_at).toLocaleString()}` : ""}
          </div>
          <button
            onClick={() => handleSync(false)}
            disabled={syncing}
            className="btn-primary text-xs flex items-center gap-2"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Syncing Fills..." : "Sync New Fills"}
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="panel-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1 bg-[var(--bg-subtle)] p-1 rounded-xl border border-[var(--border-subtle)]">
            {(["7d", "30d", "90d", "all"] as const).map((p) => (
              <button
                key={p}
                onClick={() => setPeriod(p)}
                className={`px-3 py-1 rounded-lg text-xs font-semibold transition-colors ${
                  period === p
                    ? "bg-[#C66A32] text-white"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                {p === "all" ? "All Time" : p.toUpperCase()}
              </button>
            ))}
          </div>

          <select
            aria-label="Filter by contract symbol"
            value={symbolFilter}
            onChange={(e) => setSymbolFilter(e.target.value)}
            className="input-dark text-xs py-1.5"
          >
            <option value="ALL">All Instruments</option>
            {(data?.available_symbols || []).map((sym: string) => (
              <option key={sym} value={sym}>{sym}</option>
            ))}
          </select>

          <select
            aria-label="Filter by contract type"
            value={contractFilter}
            onChange={(e) => setContractFilter(e.target.value)}
            className="input-dark text-xs py-1.5"
          >
            <option value="ALL">All Contract Types</option>
            {(data?.available_contract_types || []).map((ct: string) => (
              <option key={ct} value={ct}>{ct}</option>
            ))}
          </select>
        </div>

        <button onClick={resetFilters} className="btn-secondary text-xs flex items-center gap-1.5 py-1.5 px-3">
          <RotateCcw className="h-3.5 w-3.5" /> Reset Filters
        </button>
      </div>

      {err && (
        <div className="p-4 rounded-xl bg-[#D94B43]/10 border border-[#D94B43]/30 text-sm text-[#D94B43]">
          {err}
        </div>
      )}

      {summary.unsupported_fills_count > 0 && (
        <div className="p-3.5 rounded-xl bg-[#E6A23C]/12 border border-[#E6A23C]/40 text-xs text-[var(--text-primary)] flex items-start gap-2.5">
          <AlertTriangle className="h-4 w-4 text-[#E6A23C] shrink-0 mt-0.5" />
          <span>
            <strong>Explicit Unsupported Accounting Notice:</strong> {summary.unsupported_fills_count} fill(s) belong to unsupported settlement/quanto contract types and are excluded from authoritative realised P&amp;L rather than estimated.
          </span>
        </div>
      )}

      {loading ? (
        <SkeletonBlock lines={5} />
      ) : summary.execution_count === 0 ? (
        <div className="panel-card p-6">
          <EmptyState
            title="No fills recorded for the selected filters"
            description="Connect your Delta Exchange account and click 'Sync New Fills' to import execution history via GET /v2/fills."
            action={
              <button onClick={() => handleSync(false)} disabled={syncing} className="btn-primary text-xs">
                Sync Delta Fills Now
              </button>
            }
          />
        </div>
      ) : (
        <>
          {/* Summary KPI Grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <KpiCard
              label="Net Realised P&L"
              value={`${summary.net_realized_pnl >= 0 ? "+" : ""}$${Number(summary.net_realized_pnl).toFixed(2)}`}
              subtext={`Gross: $${Number(summary.gross_realized_pnl).toFixed(2)}`}
              tone={summary.net_realized_pnl >= 0 ? "healthy" : "critical"}
            />
            <KpiCard
              label="Commissions Paid"
              value={`$${Number(summary.total_commissions).toFixed(2)}`}
              subtext={`${summary.taker_fee_share_pct}% from taker orders (${summary.fee_to_notional_bps} bps)`}
              tone="warning"
            />
            <KpiCard
              label="Maker / Taker Split"
              value={`${summary.maker_share_pct}% / ${summary.taker_share_pct}%`}
              subtext={`${summary.maker_count} maker · ${summary.taker_count} taker`}
              tone="brand"
            />
            <KpiCard
              label="Executions & Risk Streaks"
              value={summary.execution_count}
              subtext={`Max loss streak: ${summary.max_loss_streak} · Liquidations: ${summary.liquidation_events}`}
              tone={summary.liquidation_events > 0 ? "critical" : "default"}
            />
          </div>

          {/* Charts: Cumulative Realised P&L Curve + Daily Activity */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="panel-card p-5 lg:col-span-2">
              <div className="mb-3">
                <h2 className="text-base font-bold text-[var(--text-heading)]">
                  Realised P&amp;L vs. Cumulative Fees
                </h2>
                <p className="text-xs text-[var(--text-muted)]">
                  FIFO-reconstructed net realised performance compared with commission drag across selected fills.
                </p>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data?.pnl_curve || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="label" tick={{ fill: "var(--chart-axis)", fontSize: 11 }} minTickGap={24} />
                    <YAxis tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--tooltip-bg)",
                        borderColor: "var(--tooltip-border)",
                        borderRadius: "12px",
                        fontSize: "12px",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="cumulative_gross_pnl"
                      name="Gross P&L ($)"
                      stroke="#E9A36B"
                      fill="#E9A36B"
                      fillOpacity={0.14}
                      strokeWidth={2}
                    />
                    <Area
                      type="monotone"
                      dataKey="cumulative_net_pnl"
                      name="Net P&L ($)"
                      stroke="#27865B"
                      fill="#27865B"
                      fillOpacity={0.16}
                      strokeWidth={2.5}
                    />
                    <Area
                      type="monotone"
                      dataKey="cumulative_fees"
                      name="Cumulative Fees ($)"
                      stroke="#D94B43"
                      fill="#D94B43"
                      fillOpacity={0.08}
                      strokeWidth={1.8}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel-card p-5">
              <div className="mb-3">
                <h2 className="text-base font-bold text-[var(--text-heading)]">Daily Execution Activity</h2>
                <p className="text-xs text-[var(--text-muted)]">
                  Avg {summary.avg_executions_per_active_day} fills/day over {summary.active_trading_days} active day(s).
                </p>
              </div>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data?.activity_by_day || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis dataKey="date" tick={{ fill: "var(--chart-axis)", fontSize: 10 }} />
                    <YAxis tick={{ fill: "var(--chart-axis)", fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--tooltip-bg)",
                        borderColor: "var(--tooltip-border)",
                        borderRadius: "12px",
                        fontSize: "12px",
                      }}
                    />
                    <Bar dataKey="executions" name="Executions" fill="#C66A32" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Behavioural Insights */}
          <div className="panel-card p-5 space-y-4">
            <div>
              <h2 className="text-base font-bold text-[var(--text-heading)]">Behavioural Insights</h2>
              <p className="text-xs text-[var(--text-muted)]">
                Each finding cites exact fill records and observed metrics — descriptive only, never causal guarantees.
              </p>
            </div>
            {insights.length === 0 ? (
              <div className="subtle-surface p-4 rounded-xl text-xs text-[var(--text-muted)] flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-[#27865B]" />
                No adverse fee dominance, liquidation events, or unusual frequency spikes detected in this slice.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {insights.map((ins, i) => (
                  <div key={i} className="p-4 rounded-xl subtle-surface border border-[var(--border-subtle)] space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-bold text-sm text-[var(--text-primary)]">{ins.title}</span>
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-[#C66A32]/15 text-[#C66A32] shrink-0">
                        {ins.severity} · {ins.confidence}
                      </span>
                    </div>
                    <p className="text-xs text-[var(--text-primary)]">{ins.observation}</p>
                    <p className="text-xs text-[var(--text-muted)]">{ins.explanation}</p>
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[10px] font-semibold uppercase text-[var(--text-muted)]">
                        Evidence ({ins.period_key}):
                      </span>
                      {(ins.evidence_refs || []).slice(0, 4).map((ref: string) => (
                        <span
                          key={ref}
                          className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)]"
                        >
                          {ref}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Instrument Performance Breakdown */}
          <div className="panel-card p-5 space-y-3 overflow-x-auto">
            <h2 className="text-base font-bold text-[var(--text-heading)]">Performance by Instrument</h2>
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-muted)] uppercase">
                  <th className="py-2 pr-3">Instrument</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3 text-right">Fills</th>
                  <th className="py-2 px-3 text-right">Notional ($)</th>
                  <th className="py-2 px-3 text-right">Fees ($)</th>
                  <th className="py-2 px-3 text-right">Net P&amp;L</th>
                  <th className="py-2 pl-3">Accounting</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)] tabular-nums">
                {instruments.map((row) => (
                  <tr key={row.symbol}>
                    <td className="py-2.5 pr-3 font-bold text-[var(--text-primary)]">{row.symbol}</td>
                    <td className="py-2.5 px-3 text-[var(--text-muted)]">{row.contract_type}</td>
                    <td className="py-2.5 px-3 text-right">{row.executions}</td>
                    <td className="py-2.5 px-3 text-right">${Number(row.notional_usd).toLocaleString()}</td>
                    <td className="py-2.5 px-3 text-right text-[#E6A23C]">${Number(row.fees).toFixed(2)}</td>
                    <td
                      className={`py-2.5 px-3 text-right font-semibold ${
                        row.net_pnl >= 0 ? "text-[#27865B]" : "text-[#D94B43]"
                      }`}
                    >
                      {row.accounting_status === "UNSUPPORTED" ? "—" : `${row.net_pnl >= 0 ? "+" : ""}${row.net_pnl.toFixed(2)}`}
                    </td>
                    <td className="py-2.5 pl-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                          row.accounting_status === "VALIDATED"
                            ? "bg-[#27865B]/12 text-[#27865B]"
                            : "bg-[#E6A23C]/15 text-[#9B6615]"
                        }`}
                      >
                        {row.accounting_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Recent Executions Table */}
          <div className="panel-card p-5 space-y-3 overflow-x-auto">
            <h2 className="text-base font-bold text-[var(--text-heading)]">Recent Executions (Synced Ledger)</h2>
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-muted)] uppercase">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 px-3">Fill ID</th>
                  <th className="py-2 px-3">Instrument</th>
                  <th className="py-2 px-3">Side / Role</th>
                  <th className="py-2 px-3 text-right">Size</th>
                  <th className="py-2 px-3 text-right">Fill Price</th>
                  <th className="py-2 px-3 text-right">Fee</th>
                  <th className="py-2 px-3 text-right">Net P&amp;L</th>
                  <th className="py-2 pl-3 text-right">Resulting Pos</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)] tabular-nums">
                {recentFills.slice(0, 30).map((f) => (
                  <tr key={f.id}>
                    <td className="py-2 pr-3 text-[var(--text-muted)] whitespace-nowrap">
                      {new Date(f.executed_at).toLocaleString()}
                    </td>
                    <td className="py-2 px-3 font-mono text-[11px]">{f.exchange_fill_id}</td>
                    <td className="py-2 px-3 font-semibold">{f.symbol}</td>
                    <td className="py-2 px-3">
                      <span className={f.side === "buy" ? "text-[#27865B] font-bold" : "text-[#D94B43] font-bold"}>
                        {f.side.toUpperCase()}
                      </span>{" "}
                      <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-[var(--bg-hover)]">
                        {f.role}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right">{f.size}</td>
                    <td className="py-2 px-3 text-right">{f.price}</td>
                    <td className="py-2 px-3 text-right">{f.commission}</td>
                    <td
                      className={`py-2 px-3 text-right font-semibold ${
                        f.net_pnl === null ? "text-[var(--text-muted)]" : f.net_pnl >= 0 ? "text-[#27865B]" : "text-[#D94B43]"
                      }`}
                    >
                      {f.accounting_status === "UNSUPPORTED" ? "UNSUPPORTED" : Number(f.net_pnl).toFixed(2)}
                    </td>
                    <td className="py-2 pl-3 text-right font-mono">{f.resulting_position_size}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};

