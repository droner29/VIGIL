import React, { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  KeyRound,
  Lock,
  ShieldCheck,
  X,
} from "lucide-react";
import { v2Request } from "../api/client";
import { useToast } from "./ui/VigilUI";

interface OnboardingWizardProps {
  open: boolean;
  onClose: () => void;
  onCompleted: () => void;
}

export const OnboardingWizard: React.FC<OnboardingWizardProps> = ({
  open,
  onClose,
  onCompleted,
}) => {
  const { pushToast } = useToast();
  const [step, setStep] = useState<number>(1);
  const [environment, setEnvironment] = useState<"india_testnet" | "india_live">("india_testnet");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [dryRunDefault, setDryRunDefault] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [connResult, setConnResult] = useState<any>(null);
  const [syncResult, setSyncResult] = useState<any>(null);
  const [posResult, setPosResult] = useState<any>(null);

  if (!open) return null;

  const verifyConnection = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await v2Request("/delta/connect", {
        method: "POST",
        body: JSON.stringify({
          environment,
          api_key: apiKey.trim() || null,
          api_secret: apiSecret.trim() || null,
          dry_run_default: dryRunDefault,
          verify_now: true,
        }),
      });
      setConnResult(res);
      setApiSecret("");
      pushToast("Delta Connection Verified", `Authenticated on ${environment.toUpperCase()}.`, "success");
      setStep(5);
    } catch (err: any) {
      setErrorMsg(err?.message || "Delta authentication failed. Check API key, secret, and IP whitelist.");
    } finally {
      setBusy(false);
    }
  };

  const syncTradeDna = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await v2Request("/trade-dna/sync", {
        method: "POST",
        body: JSON.stringify({ environment }),
      });
      setSyncResult(res);
      pushToast("Trade DNA Imported", `Synced ${res?.sync?.inserted_fills ?? 0} fills.`, "success");
      setStep(7);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed syncing fills from Delta Exchange.");
    } finally {
      setBusy(false);
    }
  };

  const fetchPositions = async () => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await v2Request(`/positions?environment=${environment}`);
      setPosResult(res);
      setStep(8);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed fetching live positions.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="onboarding-title"
    >
      <div className="panel-card w-full max-w-2xl p-6 max-h-[90vh] overflow-y-auto shadow-2xl">
        <div className="flex items-center justify-between pb-4 border-b border-[var(--border-subtle)]">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-wider text-[#C66A32]">
              Guided Onboarding · Step {step} of 8
            </p>
            <h2 id="onboarding-title" className="text-xl font-bold text-[var(--text-heading)]">
              Connect Delta Exchange to VIGIL
            </h2>
          </div>
          <button
            onClick={onClose}
            aria-label="Close onboarding wizard"
            className="p-2 rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Progress Track */}
        <div className="grid grid-cols-8 gap-1.5 my-4">
          {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
            <div
              key={n}
              className={`h-1.5 rounded-full transition-colors ${
                n <= step ? "bg-[#C66A32]" : "bg-[var(--border-subtle)]"
              }`}
            />
          ))}
        </div>

        {errorMsg && (
          <div className="mb-4 p-3.5 rounded-xl bg-[#D94B43]/10 border border-[#D94B43]/30 text-sm text-[#D94B43] flex items-start gap-2.5">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <div>{errorMsg}</div>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-4">
            <p className="text-sm text-[var(--text-primary)] leading-relaxed">
              Welcome to <strong>VIGIL</strong> — <em>Your Strategy. Under Watch.</em> In under two minutes you can connect your Delta Exchange account securely:
            </p>
            <div className="grid sm:grid-cols-2 gap-3 text-sm">
              <div className="subtle-surface p-4 rounded-xl">
                <div className="font-semibold text-[var(--text-heading)] mb-1">1. Trade DNA (GET /v2/fills)</div>
                <p className="text-xs text-[var(--text-muted)]">
                  Reconstructs FIFO realised P&L, maker vs. taker commission drag, and evidence-backed trading insights.
                </p>
              </div>
              <div className="subtle-surface p-4 rounded-xl">
                <div className="font-semibold text-[var(--text-heading)] mb-1">2. Adaptive Position Guard</div>
                <p className="text-xs text-[var(--text-muted)]">
                  Previews volatility-aware whole-position brackets (POST & PUT /v2/orders/bracket) with Dry-Run safety enabled by default.
                </p>
              </div>
            </div>
            <div className="flex justify-end pt-2">
              <button onClick={() => setStep(2)} className="btn-primary flex items-center gap-2">
                Choose Environment <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <p className="text-sm text-[var(--text-muted)]">
              Select the exact Delta Exchange India environment your API key belongs to. Keys cannot be mixed across hosts.
            </p>
            <div className="grid sm:grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setEnvironment("india_testnet")}
                className={`p-4 rounded-xl border text-left transition-all ${
                  environment === "india_testnet"
                    ? "border-[#C66A32] bg-[#C66A32]/10"
                    : "border-[var(--border-subtle)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                <div className="font-bold text-sm text-[var(--text-primary)]">India Demo / Testnet (Recommended)</div>
                <div className="text-xs font-mono text-[var(--text-muted)] mt-1">cdn-ind.testnet.deltaex.org</div>
                <p className="text-xs text-[var(--text-muted)] mt-2">
                  Safe practice & testing with paper testnet balances. Supports live Dry-Run or Testnet brackets.
                </p>
              </button>
              <button
                type="button"
                onClick={() => setEnvironment("india_live")}
                className={`p-4 rounded-xl border text-left transition-all ${
                  environment === "india_live"
                    ? "border-[#C66A32] bg-[#C66A32]/10"
                    : "border-[var(--border-subtle)] hover:bg-[var(--bg-hover)]"
                }`}
              >
                <div className="font-bold text-sm text-[var(--text-primary)]">India Live Production</div>
                <div className="text-xs font-mono text-[var(--text-muted)] mt-1">api.india.delta.exchange</div>
                <p className="text-xs text-[var(--text-muted)] mt-2">
                  Real trade history & positions. Live production order execution stays disabled by default unless server policy allows it.
                </p>
              </button>
            </div>
            <div className="flex justify-between pt-2">
              <button onClick={() => setStep(1)} className="btn-secondary">Back</button>
              <button onClick={() => setStep(3)} className="btn-primary flex items-center gap-2">
                Continue <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {(step === 3 || step === 4) && (
          <div className="space-y-4">
            <div className="subtle-surface p-3.5 rounded-xl flex items-start gap-2.5 text-xs text-[var(--text-muted)]">
              <Lock className="h-4 w-4 text-[#27865B] shrink-0 mt-0.5" />
              <span>
                Your Delta API Secret is encrypted at rest using <strong>AES-256-GCM</strong> on the VIGIL server and is never returned to browser storage or JavaScript.
              </span>
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--text-heading)] mb-1">Delta API Key</label>
              <input
                type="text"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="Paste your Delta API key..."
                className="input-dark w-full font-mono text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--text-heading)] mb-1">Delta API Secret</label>
              <input
                type="password"
                value={apiSecret}
                onChange={(e) => setApiSecret(e.target.value)}
                placeholder="Paste your Delta API secret..."
                className="input-dark w-full font-mono text-sm"
              />
            </div>
            <label className="flex items-center gap-2.5 text-xs text-[var(--text-primary)] cursor-pointer">
              <input
                type="checkbox"
                checked={dryRunDefault}
                onChange={(e) => setDryRunDefault(e.target.checked)}
                className="rounded accent-[#C66A32]"
              />
              Keep Signed Dry-Run safety mode ON by default (recommended — zero live orders sent)
            </label>
            <div className="flex justify-between pt-2">
              <button onClick={() => setStep(2)} className="btn-secondary">Back</button>
              <button
                onClick={verifyConnection}
                disabled={busy || !apiKey.trim() || !apiSecret.trim()}
                className="btn-primary flex items-center gap-2"
              >
                <KeyRound className="h-4 w-4" />
                {busy ? "Verifying with Delta..." : "Verify & Connect"}
              </button>
            </div>
          </div>
        )}

        {step === 5 && (
          <div className="space-y-4">
            <div className="p-4 rounded-xl bg-[#27865B]/10 border border-[#27865B]/30 flex items-start gap-3">
              <CheckCircle2 className="h-5 w-5 text-[#27865B] shrink-0 mt-0.5" />
              <div className="text-sm">
                <div className="font-bold text-[#27865B]">Verified on {connResult?.environment}</div>
                <div className="text-xs text-[var(--text-muted)] mt-1">
                  Key: <span className="font-mono">{connResult?.api_key_masked}</span> · Execution Mode:{" "}
                  <strong>{connResult?.dry_run_default ? "DRY-RUN (Safe)" : connResult?.environment?.toUpperCase()}</strong>
                </div>
              </div>
            </div>
            <div className="subtle-surface p-4 rounded-xl space-y-2 text-xs">
              <div className="font-bold text-[var(--text-heading)]">Permission Check Explained</div>
              <p className="text-[var(--text-muted)]">
                • <strong>Read / Fills / Positions</strong>: Verified — required to run Trade DNA and inspect live margin exposure.
              </p>
              <p className="text-[var(--text-muted)]">
                • <strong>Trading (Brackets)</strong>: Only active if Trading permission was enabled on Delta AND Dry-Run mode is explicitly turned off per confirmation.
              </p>
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setStep(6)} className="btn-primary flex items-center gap-2">
                Next: Import Trade History <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {step === 6 && (
          <div className="space-y-4">
            <p className="text-sm text-[var(--text-primary)]">
              Import your execution history via <code className="text-xs bg-[var(--bg-hover)] px-1.5 py-0.5 rounded">GET /v2/fills</code> using incremental microsecond checkpoints. Duplicates are prevented automatically.
            </p>
            <div className="flex justify-between pt-2">
              <button onClick={() => setStep(5)} className="btn-secondary">Back</button>
              <button onClick={syncTradeDna} disabled={busy} className="btn-primary flex items-center gap-2">
                <Database className="h-4 w-4" />
                {busy ? "Syncing Fills..." : "Import Trade History"}
              </button>
            </div>
          </div>
        )}

        {step === 7 && (
          <div className="space-y-4">
            <div className="p-4 rounded-xl subtle-surface text-sm space-y-1">
              <div className="font-bold text-[var(--text-heading)]">Trade DNA Synchronized</div>
              <p className="text-xs text-[var(--text-muted)]">
                Inserted <strong>{syncResult?.sync?.inserted_fills ?? 0}</strong> new fills (total persisted:{" "}
                <strong>{syncResult?.sync?.total_fills ?? 0}</strong>) · Insights generated:{" "}
                <strong>{syncResult?.insights_generated ?? 0}</strong>.
              </p>
            </div>
            <div className="flex justify-end">
              <button onClick={fetchPositions} disabled={busy} className="btn-primary flex items-center gap-2">
                <ShieldCheck className="h-4 w-4" />
                {busy ? "Fetching Open Positions..." : "Fetch Live Positions"}
              </button>
            </div>
          </div>
        )}

        {step === 8 && (
          <div className="space-y-4">
            <div className="p-4 rounded-xl bg-[#27865B]/10 border border-[#27865B]/30 text-sm">
              <div className="font-bold text-[#27865B]">Ready for VIGIL Watch</div>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                Found <strong>{posResult?.positions?.length ?? 0}</strong> live open position(s) on{" "}
                <span className="font-mono">{posResult?.environment}</span>.
              </p>
            </div>
            <div className="flex justify-end">
              <button
                onClick={() => {
                  onCompleted();
                  onClose();
                }}
                className="btn-primary"
              >
                Open VIGIL Overview
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

