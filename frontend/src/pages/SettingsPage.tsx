import React, { useEffect, useState } from "react";
import { KeyRound, Moon, Save, Settings, ShieldAlert, Sun, Trash2 } from "lucide-react";
import { apiRequest, v2Request } from "../api/client";
import { OnboardingWizard } from "../components/OnboardingWizard";
import { ConfirmDialog, SkeletonBlock, useToast } from "../components/ui/VigilUI";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const { theme, setTheme } = useTheme();
  const { pushToast } = useToast();
  const [settings, setSettings] = useState<any>(null);
  const [deltaConn, setDeltaConn] = useState<any>(null);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const loadDelta = () => {
    v2Request("/delta/status").then(setDeltaConn).catch(() => null);
  };

  useEffect(() => {
    apiRequest("/settings").then(setSettings);
    loadDelta();
  }, []);

  const handleDisconnect = async () => {
    try {
      await v2Request("/delta/disconnect", { method: "DELETE" });
      setConfirmDisconnect(false);
      loadDelta();
      pushToast("Credentials Wiped", "Encrypted Delta API credentials removed from server vault.", "info");
    } catch (e: any) {
      pushToast("Disconnect Failed", e?.message || "Could not remove credentials.", "error");
    }
  };

  const handleSave = async () => {
    if (!settings) return;
    setSavedMsg(null);
    await apiRequest("/settings", {
      method: "PUT",
      body: JSON.stringify(settings.preferences),
    });
    setSavedMsg("Settings saved and audited.");
    pushToast("Preferences Saved", "VIGIL health weights and cooldowns updated.", "success");
  };

  if (!settings) return <SkeletonBlock lines={6} />;

  const prefs = settings.preferences;
  const llm = settings.llm_status;

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
          <Settings className="h-6 w-6 text-[#C66A32]" /> Platform Settings
        </h1>
        <p className="text-xs text-[var(--text-muted)] mt-0.5">
          Configure appearance, health score weights, alert cooldowns, and inspect server-side AI & data providers
        </p>
      </div>

      {savedMsg && (
        <div className="bg-[#27865B]/12 border border-[#27865B]/35 text-[#27865B] text-xs px-4 py-2.5 rounded-xl font-semibold">
          {savedMsg}
        </div>
      )}

      <OnboardingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCompleted={loadDelta}
      />

      <ConfirmDialog
        open={confirmDisconnect}
        title="Disconnect & Wipe Encrypted Credentials?"
        description="This immediately deletes your AES-256-GCM encrypted Delta API key and secret from the VIGIL server vault. Historical fills remain unless purged."
        confirmLabel="Wipe Credentials"
        tone="danger"
        onCancel={() => setConfirmDisconnect(false)}
        onConfirm={handleDisconnect}
      />

      {/* Delta Connection Vault Card */}
      <div className="panel-card p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-[#C66A32]" /> Delta Exchange Connection &amp; Credential Vault
            </h2>
            <p className="text-xs text-[var(--text-muted)]">
              Secrets are encrypted server-side with AES-256-GCM and never exposed to browser JavaScript.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setWizardOpen(true)} className="btn-primary text-xs">
              {deltaConn?.has_credentials ? "Update / Re-verify Key" : "Connect Delta Account"}
            </button>
            {deltaConn?.has_credentials && (
              <button
                type="button"
                onClick={() => setConfirmDisconnect(true)}
                className="btn-secondary text-xs text-[#D94B43] flex items-center gap-1.5"
              >
                <Trash2 className="h-3.5 w-3.5" /> Disconnect &amp; Wipe Key
              </button>
            )}
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 text-xs">
          <div className="subtle-surface px-3 py-2 flex justify-between">
            <span className="text-[var(--text-muted)]">Status</span>
            <span className="font-bold">{deltaConn?.status || "DISCONNECTED"}</span>
          </div>
          <div className="subtle-surface px-3 py-2 flex justify-between">
            <span className="text-[var(--text-muted)]">Environment</span>
            <span className="font-mono">{deltaConn?.environment || "india_testnet"}</span>
          </div>
          <div className="subtle-surface px-3 py-2 flex justify-between">
            <span className="text-[var(--text-muted)]">Masked Key</span>
            <span className="font-mono">{deltaConn?.api_key_masked || "None"}</span>
          </div>
        </div>
        {deltaConn?.allow_production_orders === false && (
          <div className="text-[11px] text-[var(--text-muted)] flex items-center gap-1.5">
            <ShieldAlert className="h-3.5 w-3.5 text-[#E6A23C]" />
            Server policy disables live production order submissions by default (<code>VIGIL_ALLOW_PRODUCTION_ORDERS=false</code>).
          </div>
        )}
      </div>

      {/* Theme Appearance Card */}
      <div className="panel-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">Interface Theme</h2>
          <p className="text-xs text-[var(--text-muted)]">
            Switch between VIGIL Warm Ivory Light Mode (default) and Espresso Dark Mode.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTheme("light")}
            className={theme === "light" ? "btn-primary" : "btn-secondary"}
          >
            <Sun className="h-3.5 w-3.5" /> Light Mode
          </button>
          <button
            type="button"
            onClick={() => setTheme("dark")}
            className={theme === "dark" ? "btn-primary" : "btn-secondary"}
          >
            <Moon className="h-3.5 w-3.5" /> Dark Mode
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="panel-card p-5 space-y-2.5 text-xs">
          <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">Operator Profile</h2>
          <div className="subtle-surface px-3 py-2 flex justify-between"><span className="text-[var(--text-muted)]">Name</span><span className="font-semibold">{user?.full_name}</span></div>
          <div className="subtle-surface px-3 py-2 flex justify-between"><span className="text-[var(--text-muted)]">Email</span><span className="font-mono">{user?.email}</span></div>
          <div className="subtle-surface px-3 py-2 flex justify-between"><span className="text-[var(--text-muted)]">Role</span><span className="font-semibold uppercase text-[#C66A32]">{user?.role}</span></div>
        </div>

        <div className="panel-card p-5 space-y-2.5 text-xs">
          <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">Forensic AI Adapter (Server-Side Only)</h2>
          <div className="subtle-surface px-3 py-2 flex justify-between"><span className="text-[var(--text-muted)]">Provider</span><span className="font-mono">{llm.configured_provider}</span></div>
          <div className="subtle-surface px-3 py-2 flex justify-between"><span className="text-[var(--text-muted)]">Model</span><span className="font-mono">{llm.model}</span></div>
          <div className="subtle-surface px-3 py-2 flex justify-between">
            <span className="text-[var(--text-muted)]">AI Explanations</span>
            <label className="flex items-center gap-2 cursor-pointer font-semibold">
              <input
                type="checkbox"
                checked={Boolean(prefs.ai_explanations_enabled ?? true)}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    preferences: { ...prefs, ai_explanations_enabled: e.target.checked },
                  })
                }
              />
              <span className={prefs.ai_explanations_enabled ? "text-[#27865B]" : "text-[#E6A23C]"}>
                {prefs.ai_explanations_enabled ? "ENABLED" : "FALLBACK ONLY"}
              </span>
            </label>
          </div>
        </div>
      </div>

      <div className="panel-card p-5 space-y-4">
        <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">
          Default Health Weights & Cooldowns
        </h2>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
          {["R", "D", "V", "L"].map((k) => (
            <div key={k}>
              <label className="block text-[var(--text-muted)] mb-1">Weight {k}</label>
              <input
                type="number"
                step="0.05"
                className="input-dark font-mono"
                value={prefs.default_weights?.[k] ?? 0.25}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    preferences: {
                      ...prefs,
                      default_weights: { ...prefs.default_weights, [k]: Number(e.target.value) },
                    },
                  })
                }
              />
            </div>
          ))}
          <div>
            <label className="block text-[var(--text-muted)] mb-1">Cooldown (min)</label>
            <input
              type="number"
              className="input-dark font-mono"
              value={prefs.alert_cooldown_minutes ?? 30}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  preferences: { ...prefs, alert_cooldown_minutes: Number(e.target.value) },
                })
              }
            />
          </div>
        </div>

        <button onClick={handleSave} className="btn-primary">
          <Save className="h-3.5 w-3.5" /> Save Preferences
        </button>
      </div>

      <div className="panel-card p-5 space-y-2.5 text-xs">
        <h2 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B] mb-1">
          Market Data Provider Adapters
        </h2>
        {(settings.providers || []).map((p: any) => (
          <div key={p.provider} className="subtle-surface px-3.5 py-2.5 flex justify-between font-mono">
            <span>{p.provider}</span>
            <span className={p.status === "READY" ? "text-[#27865B] font-semibold" : "text-[var(--text-muted)]"}>
              {p.status} ({p.mode})
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};
