import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Archive, Edit3, Pause, Play, Plus, Search, Square } from "lucide-react";
import { apiRequest } from "../api/client";
import { GradeBadge, RegimeBadge, SyntheticTag } from "../components/GradeBadge";
import { ConfirmDialog, EmptyState, SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const StrategiesPage: React.FC = () => {
  const { pushToast } = useToast();
  const [strategies, setStrategies] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sortBy, setSortBy] = useState<"name" | "health_desc" | "drawdown_desc">("name");
  const [showAdd, setShowAdd] = useState(false);
  const [editing, setEditing] = useState<any | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<any | null>(null);

  const [form, setForm] = useState({
    name: "",
    description: "",
    exchange: "NSE",
    instrument: "NIFTY 50",
    strategy_type: "Options",
    timeframe: "5m",
    data_provider: "CSV_HISTORICAL",
    monitoring_mode: "PAPER",
    strategy_identifier: "",
    max_drawdown_pct: 8.0,
    cusum_threshold: 4.0,
    ph_threshold: 0.03,
    is_synthetic: false,
  });

  const loadStrategies = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (search) params.set("search", search);
      const res = await apiRequest<{ items: any[] }>(`/strategies?${params.toString()}`);
      setStrategies(res.items || []);
    } catch (err: any) {
      setError(err?.message || "Failed to load strategies");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadStrategies();
  }, [search]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!form.name.trim() || !form.strategy_identifier.trim()) {
      setError("Strategy name and identifier are required.");
      return;
    }
    try {
      await apiRequest("/strategies", {
        method: "POST",
        body: JSON.stringify({
          name: form.name.trim(),
          description: form.description,
          exchange: form.exchange,
          instrument: form.instrument,
          strategy_type: form.strategy_type,
          timeframe: form.timeframe,
          data_provider: form.data_provider,
          monitoring_mode: form.monitoring_mode,
          strategy_identifier: form.strategy_identifier.trim(),
          is_synthetic: form.is_synthetic,
          risk_config: {
            max_drawdown_pct: Number(form.max_drawdown_pct),
            cusum_threshold: Number(form.cusum_threshold),
            ph_threshold: Number(form.ph_threshold),
          },
        }),
      });
      setShowAdd(false);
      setForm({ ...form, name: "", strategy_identifier: "", description: "" });
      pushToast("Strategy Registered", "Now under VIGIL runtime watch.", "success");
      await loadStrategies();
    } catch (err: any) {
      setError(err?.message || "Failed to register strategy.");
    }
  };

  const handleEditSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      await apiRequest(`/strategies/${editing.id}`, {
        method: "PUT",
        body: JSON.stringify({
          name: editing.name,
          description: editing.description,
          instrument: editing.instrument,
          timeframe: editing.timeframe,
          monitoring_mode: editing.monitoring_mode,
          risk_config: {
            max_drawdown_pct: Number(editing.max_drawdown_pct ?? 8),
            cusum_threshold: Number(editing.cusum_threshold ?? 4),
            ph_threshold: Number(editing.ph_threshold ?? 0.03),
          },
        }),
      });
      pushToast("Configuration Updated", `${editing.name} saved.`, "success");
      setEditing(null);
      await loadStrategies();
    } catch (err: any) {
      pushToast("Update Failed", err?.message || "Could not update strategy.", "error");
    }
  };

  const updateStatus = async (id: string, status: string) => {
    await apiRequest(`/strategies/${id}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
    });
    pushToast("Monitoring Status Updated", `Strategy set to ${status}.`, "info");
    await loadStrategies();
  };

  const visible = useMemo(() => {
    const filtered = strategies.filter(
      (s) =>
        (!typeFilter || s.strategy_type === typeFilter) &&
        (!statusFilter || s.status === statusFilter)
    );
    return [...filtered].sort((a, b) => {
      if (sortBy === "health_desc") {
        return (b.latest_health?.health_score ?? -1) - (a.latest_health?.health_score ?? -1);
      }
      if (sortBy === "drawdown_desc") {
        return (b.latest_drawdown_pct ?? 0) - (a.latest_drawdown_pct ?? 0);
      }
      return String(a.name).localeCompare(String(b.name));
    });
  }, [strategies, typeFilter, statusFilter, sortBy]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B]">My Strategies</h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Register monitored strategies, edit risk thresholds, and inspect statistical health
          </p>
        </div>
        <button onClick={() => setShowAdd((v) => !v)} className="btn-primary">
          <Plus className="h-4 w-4" /> Add Strategy
        </button>
      </div>

      {error && (
        <div role="alert" className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-4 py-2.5 rounded-xl font-medium">
          {error}
        </div>
      )}

      {showAdd && (
        <form onSubmit={handleCreate} className="panel-card p-6 space-y-4">
          <h2 className="text-sm font-bold text-[#75452F] dark:text-[#E9A36B]">Register Monitored Strategy</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Strategy Name</label>
              <input
                className="input-dark"
                placeholder="NIFTY Short Strangle Weekly"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Strategy Identifier</label>
              <input
                className="input-dark font-mono"
                placeholder="NIFTY-STRANGLE-01"
                value={form.strategy_identifier}
                onChange={(e) => setForm({ ...form, strategy_identifier: e.target.value })}
                required
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Strategy Type</label>
              <select
                className="input-dark"
                value={form.strategy_type}
                onChange={(e) => setForm({ ...form, strategy_type: e.target.value })}
              >
                <option value="Options">Options</option>
                <option value="Index futures">Index futures</option>
                <option value="Equity intraday">Equity intraday</option>
                <option value="Equity swing">Equity swing</option>
                <option value="Other">Other</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Exchange</label>
              <input className="input-dark" value={form.exchange} onChange={(e) => setForm({ ...form, exchange: e.target.value })} />
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Instrument</label>
              <input className="input-dark" value={form.instrument} onChange={(e) => setForm({ ...form, instrument: e.target.value })} />
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Timeframe</label>
              <select className="input-dark" value={form.timeframe} onChange={(e) => setForm({ ...form, timeframe: e.target.value })}>
                <option value="1m">1m</option>
                <option value="5m">5m</option>
                <option value="15m">15m</option>
                <option value="1h">1h</option>
                <option value="1d">1d</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Data Provider</label>
              <select className="input-dark" value={form.data_provider} onChange={(e) => setForm({ ...form, data_provider: e.target.value })}>
                <option value="CSV_HISTORICAL">CSV_HISTORICAL</option>
                <option value="PARQUET_HISTORICAL">PARQUET_HISTORICAL</option>
                <option value="SYNTHETIC_NSE">SYNTHETIC_NSE</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Monitoring Mode</label>
              <select className="input-dark" value={form.monitoring_mode} onChange={(e) => setForm({ ...form, monitoring_mode: e.target.value })}>
                <option value="PAPER">PAPER</option>
                <option value="SHADOW">SHADOW</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Max Drawdown Limit (%)</label>
              <input
                type="number"
                step="0.5"
                className="input-dark font-mono"
                value={form.max_drawdown_pct}
                onChange={(e) => setForm({ ...form, max_drawdown_pct: Number(e.target.value) })}
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Description</label>
            <textarea
              rows={2}
              className="input-dark"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder="Short strangle structure, strike selection rules, risk expectations..."
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={form.is_synthetic}
                onChange={(e) => setForm({ ...form, is_synthetic: e.target.checked })}
              />
              Mark dataset as synthetic demonstration
            </label>
            <div className="flex gap-2">
              <button type="button" onClick={() => setShowAdd(false)} className="btn-secondary">
                Cancel
              </button>
              <button type="submit" className="btn-primary">
                Register Strategy
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Search, Filters & Sort */}
      <div className="panel-card p-3.5 flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="h-4 w-4 text-[var(--text-muted)] absolute left-3 top-2.5" />
          <input
            className="input-dark pl-9 text-xs"
            placeholder="Search by strategy name or identifier..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select className="input-dark w-44 text-xs" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
          <option value="">All Strategy Types</option>
          <option value="Options">Options</option>
          <option value="Index futures">Index futures</option>
          <option value="Equity intraday">Equity intraday</option>
          <option value="Equity swing">Equity swing</option>
          <option value="Other">Other</option>
        </select>
        <select className="input-dark w-40 text-xs" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All Statuses</option>
          <option value="ACTIVE">Active</option>
          <option value="PAUSED">Paused</option>
          <option value="STOPPED">Stopped</option>
        </select>
        <select className="input-dark w-44 text-xs" value={sortBy} onChange={(e) => setSortBy(e.target.value as any)}>
          <option value="name">Sort: Name (A–Z)</option>
          <option value="health_desc">Sort: Health Score</option>
          <option value="drawdown_desc">Sort: Highest Drawdown</option>
        </select>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SkeletonBlock lines={4} />
          <SkeletonBlock lines={4} />
        </div>
      ) : visible.length === 0 ? (
        <EmptyState
          title="No matching strategies found."
          description="Register a strategy or relax your search filters to view monitored strategies."
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {visible.map((s) => (
            <div key={s.id} className="panel-card p-5 flex flex-col justify-between gap-4 hover:border-[#C66A32]/50">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <Link to={`/strategies/${s.id}`} className="text-base font-bold text-[#75452F] dark:text-[#E9A36B] hover:text-[#C66A32]">
                    {s.name}
                  </Link>
                  <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-[var(--text-muted)]">
                    <span className="font-mono">{s.strategy_identifier}</span>
                    <span>·</span>
                    <span>{s.exchange} {s.instrument}</span>
                    <span>·</span>
                    <span>{s.strategy_type}</span>
                    <SyntheticTag isSynthetic={s.is_synthetic} />
                  </div>
                </div>
                <GradeBadge grade={s.latest_health?.grade} showLabel />
              </div>

              <p className="text-xs text-[var(--text-muted)] line-clamp-2">
                {s.description || "No strategy description provided."}
              </p>

              <div className="grid grid-cols-3 gap-2.5 text-xs subtle-surface p-3">
                <div>
                  <div className="text-[10px] text-[var(--text-muted)] uppercase">Health Score</div>
                  <div className="font-mono font-bold text-[var(--text-primary)] mt-0.5">
                    {s.latest_health?.health_score != null ? `${s.latest_health.health_score.toFixed(1)}/100` : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)] uppercase">Drawdown</div>
                  <div className="font-mono font-bold text-[#D94B43] mt-0.5">
                    {(s.latest_drawdown_pct ?? 0).toFixed(2)}%
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)] uppercase">Last Updated</div>
                  <div className="font-mono text-[var(--text-primary)] mt-0.5">
                    {(s.updated_at || s.created_at || "").slice(0, 10) || "Recent"}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-subtle)] text-xs">
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                      s.status === "ACTIVE"
                        ? "bg-[#27865B]/12 text-[#27865B]"
                        : "bg-[#E6A23C]/15 text-[#B57514] dark:text-[#E6A23C]"
                    }`}
                  >
                    {s.status}
                  </span>
                  <RegimeBadge regime={s.latest_regime} />
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() =>
                      setEditing({
                        ...s,
                        max_drawdown_pct: s.risk_config_json?.max_drawdown_pct ?? 8.0,
                        cusum_threshold: s.risk_config_json?.cusum_threshold ?? 4.0,
                        ph_threshold: s.risk_config_json?.ph_threshold ?? 0.03,
                      })
                    }
                    title="Edit configuration"
                    className="btn-secondary px-2.5 py-1.5"
                  >
                    <Edit3 className="h-3.5 w-3.5 text-[#C66A32]" />
                  </button>
                  {s.status !== "ACTIVE" && (
                    <button onClick={() => updateStatus(s.id, "ACTIVE")} title="Activate" className="btn-secondary px-2.5 py-1.5">
                      <Play className="h-3.5 w-3.5 text-[#27865B]" />
                    </button>
                  )}
                  {s.status === "ACTIVE" && (
                    <button onClick={() => updateStatus(s.id, "PAUSED")} title="Pause" className="btn-secondary px-2.5 py-1.5">
                      <Pause className="h-3.5 w-3.5 text-[#E6A23C]" />
                    </button>
                  )}
                  <button onClick={() => updateStatus(s.id, "STOPPED")} title="Stop" className="btn-secondary px-2.5 py-1.5">
                    <Square className="h-3.5 w-3.5" />
                  </button>
                  <button onClick={() => setArchiveTarget(s)} title="Archive" className="btn-secondary px-2.5 py-1.5">
                    <Archive className="h-3.5 w-3.5 text-[#D94B43]" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Edit Configuration Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-xs p-4">
          <form onSubmit={handleEditSave} className="panel-card max-w-lg w-full p-6 space-y-4 shadow-card">
            <h3 className="text-base font-bold text-[#75452F] dark:text-[#E9A36B]">
              Edit Strategy Configuration
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Strategy Name</label>
                <input
                  className="input-dark"
                  value={editing.name}
                  onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Instrument</label>
                <input
                  className="input-dark"
                  value={editing.instrument}
                  onChange={(e) => setEditing({ ...editing, instrument: e.target.value })}
                />
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">Max Drawdown (%)</label>
                <input
                  type="number"
                  step="0.5"
                  className="input-dark font-mono"
                  value={editing.max_drawdown_pct}
                  onChange={(e) => setEditing({ ...editing, max_drawdown_pct: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="block text-[var(--text-muted)] mb-1">CUSUM Threshold</label>
                <input
                  type="number"
                  step="0.5"
                  className="input-dark font-mono"
                  value={editing.cusum_threshold}
                  onChange={(e) => setEditing({ ...editing, cusum_threshold: Number(e.target.value) })}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditing(null)} className="btn-secondary">
                Cancel
              </button>
              <button type="submit" className="btn-primary">
                Save Changes
              </button>
            </div>
          </form>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(archiveTarget)}
        title="Archive Strategy?"
        description={`Archiving '${archiveTarget?.name}' stops active surveillance while keeping historical telemetry and audit logs intact.`}
        confirmLabel="Archive Strategy"
        tone="danger"
        onCancel={() => setArchiveTarget(null)}
        onConfirm={() => {
          if (archiveTarget) updateStatus(archiveTarget.id, "ARCHIVED");
          setArchiveTarget(null);
        }}
      />
    </div>
  );
};
