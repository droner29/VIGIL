import React, { createContext, useCallback, useContext, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

type ToastKind = "success" | "error" | "warning" | "info";

interface ToastItem {
  id: string;
  title: string;
  message?: string;
  kind: ToastKind;
}

interface ToastContextValue {
  pushToast: (title: string, message?: string, kind?: ToastKind) => void;
}

const ToastContext = createContext<ToastContextValue | undefined>(undefined);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const pushToast = useCallback((title: string, message?: string, kind: ToastKind = "info") => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, title, message, kind }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }, []);

  const dismiss = (id: string) => setToasts((prev) => prev.filter((t) => t.id !== id));

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-2.5 max-w-sm w-full pointer-events-none px-4 sm:px-0">
        {toasts.map((t) => {
          const Icon =
            t.kind === "success"
              ? CheckCircle2
              : t.kind === "error"
              ? XCircle
              : t.kind === "warning"
              ? AlertTriangle
              : Info;
          const border =
            t.kind === "success"
              ? "border-[#27865B]/40"
              : t.kind === "error"
              ? "border-[#D94B43]/40"
              : t.kind === "warning"
              ? "border-[#E6A23C]/50"
              : "border-[#C66A32]/40";
          const iconColor =
            t.kind === "success"
              ? "text-[#27865B]"
              : t.kind === "error"
              ? "text-[#D94B43]"
              : t.kind === "warning"
              ? "text-[#E6A23C]"
              : "text-[#C66A32]";
          return (
            <div
              key={t.id}
              className={`pointer-events-auto panel-card ${border} p-3.5 shadow-card flex items-start gap-3 animate-fade-in`}
            >
              <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${iconColor}`} />
              <div className="flex-1 min-w-0 text-xs">
                <div className="font-semibold text-[var(--text-primary)]">{t.title}</div>
                {t.message && <div className="text-[var(--text-muted)] mt-0.5">{t.message}</div>}
              </div>
              <button
                onClick={() => dismiss(t.id)}
                className="text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                aria-label="Close notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
};

export function useToast() {
  const ctx = useContext(ToastContext);
  return ctx || { pushToast: () => {} };
}

export const ConfirmDialog: React.FC<{
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  tone?: "primary" | "danger";
  onConfirm: () => void;
  onCancel: () => void;
}> = ({ open, title, description, confirmLabel = "Confirm", tone = "primary", onConfirm, onCancel }) => {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
      <div className="panel-card max-w-md w-full p-6 space-y-4 shadow-card">
        <h3 className="text-base font-bold text-[#75452F] dark:text-[#E9A36B]">{title}</h3>
        <p className="text-sm text-[var(--text-muted)] leading-relaxed">{description}</p>
        <div className="flex justify-end gap-2.5 pt-2">
          <button type="button" onClick={onCancel} className="btn-secondary">
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={
              tone === "danger"
                ? "inline-flex items-center justify-center px-4 py-2 text-xs font-semibold rounded-xl bg-[#D94B43] text-white hover:opacity-90"
                : "btn-primary"
            }
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  icon?: React.ReactNode;
  subtext?: string;
  tone?: "default" | "healthy" | "warning" | "critical" | "brand";
}> = ({ label, value, icon, subtext, tone = "default" }) => {
  const accentBg =
    tone === "healthy"
      ? "bg-[#27865B]/10 text-[#27865B]"
      : tone === "warning"
      ? "bg-[#E6A23C]/15 text-[#B97B16] dark:text-[#E6A23C]"
      : tone === "critical"
      ? "bg-[#D94B43]/12 text-[#D94B43]"
      : tone === "brand"
      ? "bg-[#C66A32]/12 text-[#C66A32]"
      : "bg-[#75452F]/10 text-[#75452F] dark:text-[#E9A36B]";

  const valueColor =
    tone === "healthy"
      ? "text-[#27865B]"
      : tone === "warning"
      ? "text-[#C5821A] dark:text-[#E6A23C]"
      : tone === "critical"
      ? "text-[#D94B43]"
      : tone === "brand"
      ? "text-[#C66A32]"
      : "text-[var(--text-primary)]";

  return (
    <div className="panel-card p-4 min-w-0 overflow-hidden flex flex-col justify-between gap-2 hover:border-[#C66A32]/40">
      <div className="flex items-center justify-between gap-2 min-w-0">
        <span className="text-xs font-medium text-[var(--text-muted)] leading-snug">{label}</span>
        {icon && <div className={`h-8 w-8 shrink-0 rounded-xl flex items-center justify-center ${accentBg}`}>{icon}</div>}
      </div>
      <div className={`text-xl xl:text-2xl font-bold tracking-tight tabular-nums leading-tight break-words ${valueColor}`}>{value}</div>
      {subtext && <div className="text-[11px] text-[var(--text-muted)] break-words leading-snug">{subtext}</div>}
    </div>
  );
};

export const SkeletonBlock: React.FC<{ lines?: number }> = ({ lines = 3 }) => (
  <div className="panel-card p-5 space-y-3 animate-pulse">
    {Array.from({ length: lines }).map((_, idx) => (
      <div key={idx} className="h-4 rounded-lg bg-[#EFE6DC] dark:bg-[#312720]" style={{ width: `${90 - idx * 14}%` }} />
    ))}
  </div>
);

export const EmptyState: React.FC<{
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ icon, title, description, action }) => (
  <div className="panel-card p-10 text-center space-y-3">
    {icon && (
      <div className="mx-auto h-11 w-11 rounded-2xl bg-[#C66A32]/10 text-[#C66A32] flex items-center justify-center">
        {icon}
      </div>
    )}
    <h3 className="text-sm font-semibold text-[#75452F] dark:text-[#E9A36B]">{title}</h3>
    <p className="text-xs text-[var(--text-muted)] max-w-md mx-auto">{description}</p>
    {action && <div className="pt-1">{action}</div>}
  </div>
);

