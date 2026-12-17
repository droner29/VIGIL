import React, { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  Bell,
  CandlestickChart,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Dna,
  FileSearch,
  History,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Radar,
  ScrollText,
  Settings,
  ShieldCheck,
  Sliders,
  Sun,
  User,
  X,
} from "lucide-react";
import { apiRequest, v2Request } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { VigilWordmark } from "./VigilBrand";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/strategies", label: "My Strategies", icon: Layers },
  { to: "/regime", label: "Regime Radar", icon: Radar },
  { to: "/decay", label: "Decay Meter", icon: Activity },
  { to: "/health", label: "Strategy Health", icon: ShieldCheck },
  { to: "/tuner", label: "Strategy Tuner", icon: Sliders },
  { to: "/alerts", label: "Alerts", icon: AlertTriangle },
  { to: "/forensic", label: "Forensic Autopsy", icon: FileSearch },
  { to: "/replay", label: "Replay Analytics", icon: History },
  { to: "/delta", label: "Delta Exchange", icon: CandlestickChart },
  { to: "/settings", label: "Settings", icon: Settings },
];

const EXTRA_NAV_ITEMS = [
  { to: "/trade-dna", label: "Trade DNA (/v2/fills)", icon: Dna },
  { to: "/position-guard", label: "Position Guard (Bracket)", icon: ShieldCheck },
  { to: "/activity", label: "Business Impact", icon: Activity },
  { to: "/audit", label: "Audit Logs", icon: ScrollText },
];

export const Layout: React.FC = () => {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [showNotifs, setShowNotifs] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [showLegacyNav, setShowLegacyNav] = useState(false);
  const [sysHealth, setSysHealth] = useState<{ status: string; execution_mode: string } | null>(null);
  const [deltaStatus, setDeltaStatus] = useState<any>(null);
  const [recentAlerts, setRecentAlerts] = useState<any[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [lastSync, setLastSync] = useState<string>(new Date().toLocaleTimeString());

  useEffect(() => {
    const refreshStatus = () => {
      apiRequest<{ status: string; execution_mode: string }>("/health")
        .then((res) => {
          setSysHealth(res);
          setLastSync(new Date().toLocaleTimeString());
        })
        .catch(() => setSysHealth({ status: "DEGRADED", execution_mode: "PAPER" }));

      v2Request("/delta/status")
        .then(setDeltaStatus)
        .catch(() => null);

      apiRequest<{ items: any[] }>("/alerts?resolved=false&limit=5")
        .then((res) => setRecentAlerts(res.items || []))
        .catch(() => null);
    };

    refreshStatus();
    const timer = setInterval(refreshStatus, 25000);

    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws/events`);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
    } catch {
      setWsConnected(false);
    }
    return () => {
      clearInterval(timer);
      ws?.close();
    };
  }, []);

  const SidebarContent = (isMobile: boolean) => (
    <div className="flex flex-col justify-between h-full">
      <div>
        <div className="px-4 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between gap-2">
          <Link to="/" onClick={() => setMobileOpen(false)}>
            <VigilWordmark compact={!isMobile && collapsed} />
          </Link>
          {isMobile ? (
            <button
              onClick={() => setMobileOpen(false)}
              className="p-1.5 rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-hover)]"
              aria-label="Close navigation"
            >
              <X className="h-4 w-4" />
            </button>
          ) : (
            <button
              onClick={() => setCollapsed((c) => !c)}
              className="p-1.5 rounded-xl text-[var(--text-muted)] hover:text-[#C66A32] hover:bg-[var(--bg-hover)] transition-colors"
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
            </button>
          )}
        </div>

        <nav className="p-3 space-y-1" aria-label="Primary Navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setMobileOpen(false)}
              title={!isMobile && collapsed ? label : undefined}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-xl text-[13px] font-medium transition-all ${
                  isActive
                    ? "bg-[#C66A32] text-white shadow-sm"
                    : "text-[var(--text-muted)] hover:text-[#75452F] dark:hover:text-[#E9A36B] hover:bg-[var(--bg-hover)]"
                } ${!isMobile && collapsed ? "justify-center px-2" : ""}`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {(isMobile || !collapsed) && <span className="truncate">{label}</span>}
            </NavLink>
          ))}

          {(isMobile || !collapsed) && (
            <div className="pt-4 mt-4 border-t border-[var(--border-subtle)]">
              <button
                type="button"
                onClick={() => setShowLegacyNav((v) => !v)}
                className="w-full flex items-center justify-between px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              >
                <span>Delta Tools &amp; Audit</span>
                <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showLegacyNav ? "rotate-180" : ""}`} />
              </button>
              {showLegacyNav && (
                <div className="mt-1 space-y-0.5">
                  {EXTRA_NAV_ITEMS.map(({ to, label, icon: Icon }) => (
                    <NavLink
                      key={to}
                      to={to}
                      onClick={() => setMobileOpen(false)}
                      className={({ isActive }) =>
                        `flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-all ${
                          isActive
                            ? "bg-[#C66A32]/15 text-[#C66A32] font-semibold"
                            : "text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                        }`
                      }
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{label}</span>
                    </NavLink>
                  ))}
                </div>
              )}
            </div>
          )}
        </nav>
      </div>

      {/* Persistent API Connection Status Footer */}
      <div className="p-3 border-t border-[var(--border-subtle)] space-y-2.5 text-xs">
        {(isMobile || !collapsed) ? (
          <div className="subtle-surface p-3 space-y-1.5 text-[11px]">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-muted)] font-medium">VIGIL Engine</span>
              <span className={sysHealth?.status === "OK" ? "text-[#27865B] font-semibold" : "text-[#D94B43] font-semibold"}>
                ● {sysHealth?.status || "CHECKING"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-muted)] font-medium">Delta API</span>
              <span className={deltaStatus?.connected ? "text-[#27865B] font-semibold" : "text-[#C66A32] font-semibold"}>
                {deltaStatus?.connected ? `Verified (${deltaStatus.environment})` : "Not Connected"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-muted)] font-medium">Stream / Mode</span>
              <span className="text-[#75452F] dark:text-[#E9A36B] font-semibold">
                {wsConnected ? "WS Live" : "Synced"} · {sysHealth?.execution_mode || "PAPER"}
              </span>
            </div>
          </div>
        ) : (
          <div className="flex justify-center py-1">
            <span
              title={`Engine: ${sysHealth?.status || "CHECKING"}`}
              className={`h-2.5 w-2.5 rounded-full ${sysHealth?.status === "OK" ? "bg-[#27865B]" : "bg-[#E6A23C]"}`}
            />
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={`hidden lg:flex flex-col shrink-0 bg-[var(--bg-surface)] border-r border-[var(--border-subtle)] transition-all duration-200 ${
          collapsed ? "w-20" : "w-64"
        }`}
      >
        {SidebarContent(false)}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/40 backdrop-blur-xs" onClick={() => setMobileOpen(false)} />
          <aside className="relative w-72 max-w-[85vw] bg-[var(--bg-surface)] border-r border-[var(--border-subtle)] h-full z-10">
            {SidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 h-16 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/90 backdrop-blur-md px-4 lg:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(true)}
              className="lg:hidden p-2 rounded-xl border border-[var(--border-subtle)] text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="hidden sm:flex items-center gap-2.5 text-xs">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#27865B]/10 text-[#27865B] font-semibold">
                <span className="h-1.5 w-1.5 rounded-full bg-[#27865B] animate-pulse" />
                Markets Connected
              </span>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#E9A36B]/20 text-[#75452F] dark:text-[#E9A36B] font-semibold">
                Guardrail: {deltaStatus?.dry_run_default === false ? `${deltaStatus?.environment?.toUpperCase() || "LIVE KEY"}` : "DRY-RUN DEFAULT"}
              </span>
              <span className="hidden xl:inline text-[var(--text-muted)]">
                Last sync: {lastSync}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5 relative">
            <button
              onClick={toggleTheme}
              className="p-2 rounded-xl border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[#C66A32] hover:bg-[var(--bg-hover)] transition-colors"
              title={theme === "light" ? "Switch to Dark Mode" : "Switch to Light Mode"}
              aria-label="Toggle color theme"
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>

            <div className="relative">
              <button
                onClick={() => {
                  setShowNotifs((v) => !v);
                  setShowProfile(false);
                }}
                className="relative p-2 rounded-xl border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[#C66A32] hover:bg-[var(--bg-hover)] transition-colors"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" />
                {recentAlerts.length > 0 && (
                  <span className="absolute -top-1 -right-1 h-4 min-w-[16px] px-1 rounded-full bg-[#D94B43] text-white text-[10px] font-bold flex items-center justify-center">
                    {recentAlerts.length}
                  </span>
                )}
              </button>

              {showNotifs && (
                <div className="absolute right-0 mt-2 w-80 panel-card p-4 shadow-card z-40 space-y-2.5">
                  <div className="flex items-center justify-between text-xs font-semibold text-[#75452F] dark:text-[#E9A36B]">
                    <span>Active Risk Notifications</span>
                    <Link to="/alerts" onClick={() => setShowNotifs(false)} className="text-[#C66A32] hover:underline">
                      View All
                    </Link>
                  </div>
                  {recentAlerts.length === 0 ? (
                    <div className="text-xs text-[var(--text-muted)] py-3 text-center">No unresolved alerts.</div>
                  ) : (
                    <div className="space-y-2 max-h-60 overflow-y-auto">
                      {recentAlerts.map((a) => (
                        <div key={a.id} className="subtle-surface p-2.5 text-xs">
                          <div className="font-semibold text-[#C66A32]">{a.severity} · {a.category}</div>
                          <div className="text-[var(--text-primary)] mt-0.5 line-clamp-2">{a.message}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="relative">
              <button
                onClick={() => {
                  setShowProfile((v) => !v);
                  setShowNotifs(false);
                }}
                className="flex items-center gap-2 pl-2 pr-3 py-1.5 rounded-xl border border-[var(--border-subtle)] hover:bg-[var(--bg-hover)] transition-colors"
              >
                <div className="h-7 w-7 rounded-lg bg-[#C66A32]/15 text-[#C66A32] flex items-center justify-center font-bold text-xs">
                  {user?.full_name?.[0]?.toUpperCase() || <User className="h-3.5 w-3.5" />}
                </div>
                <div className="hidden md:block text-left leading-tight">
                  <div className="text-xs font-semibold text-[var(--text-primary)]">{user?.full_name}</div>
                  <div className="text-[10px] text-[var(--text-muted)] uppercase">{user?.role}</div>
                </div>
              </button>

              {showProfile && (
                <div className="absolute right-0 mt-2 w-56 panel-card p-3 shadow-card z-40 space-y-2 text-xs">
                  <div className="px-2 py-1 border-b border-[var(--border-subtle)]">
                    <div className="font-semibold text-[var(--text-primary)]">{user?.full_name}</div>
                    <div className="text-[11px] text-[var(--text-muted)] truncate">{user?.email}</div>
                  </div>
                  <Link
                    to="/settings"
                    onClick={() => setShowProfile(false)}
                    className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-[var(--bg-hover)] text-[var(--text-primary)]"
                  >
                    <Settings className="h-3.5 w-3.5 text-[#C66A32]" />
                    Platform Settings
                  </Link>
                  <button
                    onClick={logout}
                    className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-[#D94B43]/10 text-[#D94B43]"
                    aria-label="Logout"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-8 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>

        <footer className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]/60 px-6 py-4 text-xs text-[var(--text-muted)]">
          <div className="max-w-[1440px] mx-auto flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="text-[#75452F] dark:text-[#E9A36B]">VIGIL</strong> — Your Strategy. Under Watch. · Runtime Strategy Intelligence & Risk Protection Platform
            </div>
            <div>Human-Approved Risk Guardrails · Non-Autonomous Execution</div>
          </div>
        </footer>
      </div>
    </div>
  );
};
