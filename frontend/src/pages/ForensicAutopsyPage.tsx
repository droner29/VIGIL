import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Download, FileSearch, Printer, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { apiRequest } from "../api/client";
import { SkeletonBlock, useToast } from "../components/ui/VigilUI";

export const ForensicAutopsyPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const { pushToast } = useToast();
  const [incidents, setIncidents] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState(searchParams.get("incident") || "");
  const [autopsy, setAutopsy] = useState<any>(null);
  const [aiEnabled, setAiEnabled] = useState<boolean>(true);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    apiRequest<{ preferences: any }>("/settings").then((s) => {
      if (s?.preferences && typeof s.preferences.ai_explanations_enabled === "boolean") {
        setAiEnabled(s.preferences.ai_explanations_enabled);
      }
    });
    apiRequest<{ items: any[] }>("/incidents").then((res) => {
      const items = res.items || [];
      setIncidents(items);
      if (!selectedId && items.length) {
        setSelectedId(items[0].id);
      }
    });
  }, []);

  const loadAutopsy = async (incId: string, regenerate = false, overrideAi?: boolean) => {
    if (!incId) return;
    setLoading(true);
    try {
      const flag = overrideAi !== undefined ? overrideAi : aiEnabled;
      const res = await apiRequest(`/incidents/${incId}/autopsy?regenerate=${regenerate}&ai_enabled=${flag}`);
      setAutopsy(res);
      if (regenerate) {
        pushToast("VIGIL Forensic Report Generated", "Evidence-grounded autopsy updated.", "success");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedId) loadAutopsy(selectedId, false);
  }, [selectedId]);

  const toggleAiExplanations = async () => {
    const next = !aiEnabled;
    setAiEnabled(next);
    await apiRequest("/settings", {
      method: "PUT",
      body: JSON.stringify({ ai_explanations_enabled: next }),
    });
    if (selectedId) {
      await loadAutopsy(selectedId, true, next);
    }
  };

  const downloadMarkdown = () => {
    if (!autopsy) return;
    const content =
      autopsy.raw_markdown ||
      `# VIGIL Forensic Autopsy Report\n\nGenerated: ${autopsy.generated_at}\nSource: ${autopsy.generation_source_label}\n\n${JSON.stringify(autopsy.report, null, 2)}`;
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vigil-forensic-autopsy-${selectedId.slice(0, 8)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const rep = autopsy?.report;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 no-print">
        <div>
          <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
            <FileSearch className="h-6 w-6 text-[#C66A32]" /> AI Forensic Autopsy (Read-Only)
          </h1>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            Evidence-grounded explanations of stored telemetry & deterministic policy outputs — zero autonomous trading authority
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={toggleAiExplanations}
            className={`px-3 py-2 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition-colors ${
              aiEnabled
                ? "bg-[#27865B]/12 border-[#27865B]/35 text-[#27865B]"
                : "bg-[var(--bg-surface)] border-[var(--border-subtle)] text-[var(--text-muted)]"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            AI Explanations: {aiEnabled ? "ENABLED" : "FALLBACK ONLY"}
          </button>

          <select value={selectedId} onChange={(e) => setSelectedId(e.target.value)} className="input-dark w-64 text-xs">
            {incidents.map((inc) => (
              <option key={inc.id} value={inc.id}>
                [{inc.severity}] {inc.title}
              </option>
            ))}
          </select>

          <button onClick={() => loadAutopsy(selectedId, true)} disabled={!selectedId || loading} className="btn-primary">
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Generate Report
          </button>

          {autopsy && (
            <>
              <button onClick={() => window.print()} className="btn-secondary">
                <Printer className="h-3.5 w-3.5 text-[#C66A32]" /> Export PDF
              </button>
              <button onClick={downloadMarkdown} className="btn-secondary">
                <Download className="h-3.5 w-3.5" /> .MD
              </button>
            </>
          )}
        </div>
      </div>

      {loading && <SkeletonBlock lines={6} />}

      {!loading && incidents.length === 0 && (
        <div className="panel-card p-8 text-center text-xs text-[var(--text-muted)]">
          No incidents recorded yet. Incidents appear when strategies drift, enter high-volatility regimes, or breach limits.
        </div>
      )}

      {!loading && autopsy && rep && (
        <div className="space-y-5">
          {/* Print Header & Source Epistemic Banner */}
          <div className="panel-card p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="h-4 w-4 text-[#27865B]" />
              <span className="font-semibold text-[var(--text-primary)]">
                {autopsy.generation_source_label || autopsy.provider}
              </span>
              <span className="font-mono text-[var(--text-muted)]">({autopsy.model_name})</span>
            </div>
            {autopsy.is_fallback ? (
              <span className="px-3 py-1 rounded-full bg-[#E6A23C]/15 border border-[#E6A23C]/35 text-[#B57514] dark:text-[#E6A23C] font-semibold">
                Deterministic Evidence Synthesis (Read-Only)
              </span>
            ) : (
              <span className="px-3 py-1 rounded-full bg-[#27865B]/12 border border-[#27865B]/35 text-[#27865B] font-semibold">
                AI-Assisted Explanation (Read-Only · Cannot Override Policy Engine)
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Section title="1. Incident Summary" body={rep.incident_summary} />
            <Section title="3. What Changed" body={rep.what_changed} />
            <Section title="5. Market Regime Context" body={rep.market_context} />
            <Section title="6. Strategy Performance Deterioration" body={rep.strategy_performance_context} />
            <Section title="8. Deterministic Risk-Policy Decision" body={rep.policy_recommendation} highlight />
            <Section title="9. Limitations & Uncertainty" body={rep.limitations_and_uncertainty} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="panel-card p-5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#C66A32] mb-3">
                2. Timeline of Events
              </h3>
              <ul className="space-y-2 text-xs text-[var(--text-primary)] list-disc pl-4 leading-relaxed">
                {(rep.incident_timeline || []).map((item: string, i: number) => (
                  <li key={i}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="panel-card p-5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#C66A32] mb-3">
                4. Statistical Evidence
              </h3>
              <div className="space-y-2 text-xs">
                {(rep.statistical_evidence?.observed_facts || []).map((f: string, i: number) => (
                  <div key={i} className="subtle-surface p-2.5">
                    <span className="font-mono font-semibold text-[#27865B]">[CONFIRMED FACT] </span>
                    {f}
                  </div>
                ))}
                {(rep.statistical_evidence?.statistical_signals || []).map((s: string, i: number) => (
                  <div key={i} className="subtle-surface p-2.5">
                    <span className="font-mono font-semibold text-[#C66A32]">[MODEL SIGNAL] </span>
                    {s}
                  </div>
                ))}
              </div>
            </div>

            <div className="panel-card p-5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-[#C66A32] mb-3">
                7. Contributing Factors
              </h3>
              <div className="space-y-2 text-xs">
                {(rep.contributing_factors?.observed_contributing_factors || []).map((f: string, i: number) => (
                  <div key={i} className="subtle-surface p-2.5">
                    <span className="font-mono font-semibold text-[#75452F] dark:text-[#E9A36B]">[OBSERVED] </span>
                    {f}
                  </div>
                ))}
                {(rep.contributing_factors?.unverified_hypotheses || []).map((h: string, i: number) => (
                  <div key={i} className="subtle-surface p-2.5">
                    <span className="font-mono font-semibold text-[#E6A23C]">[AI HYPOTHESIS] </span>
                    {h}
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="panel-card p-5">
            <div className="text-xs font-bold uppercase tracking-wider text-[#75452F] dark:text-[#E9A36B] mb-2.5 flex items-center gap-2">
              <FileSearch className="h-4 w-4 text-[#C66A32]" />
              Traceable Evidence References ({(autopsy.evidence_refs || []).length})
            </div>
            <div className="flex flex-wrap gap-2">
              {(autopsy.evidence_refs || []).map((ref: string) => (
                <span key={ref} className="text-[11px] font-mono px-2.5 py-1 rounded-lg subtle-surface text-[var(--text-muted)]">
                  {ref}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

const Section: React.FC<{ title: string; body: any; highlight?: boolean }> = ({ title, body, highlight }) => (
  <div className={`panel-card p-5 ${highlight ? "border-[#C66A32]/40 bg-gradient-to-br from-[var(--bg-surface)] to-[#E9A36B]/10" : ""}`}>
    <h3 className="text-xs font-bold uppercase tracking-wider text-[#C66A32] mb-2">{title}</h3>
    <p className="text-xs text-[var(--text-primary)] leading-relaxed whitespace-pre-wrap">
      {typeof body === "string" ? body : JSON.stringify(body, null, 2)}
    </p>
  </div>
);
