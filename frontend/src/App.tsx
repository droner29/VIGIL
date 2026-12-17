import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { VigilWordmark } from "./components/VigilBrand";
import { ToastProvider } from "./components/ui/VigilUI";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { AlertCentrePage } from "./pages/AlertCentrePage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DecayMeterPage } from "./pages/DecayMeterPage";
import { DeltaExchangePage } from "./pages/DeltaExchangePage";
import { ForensicAutopsyPage } from "./pages/ForensicAutopsyPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewV2Page } from "./pages/OverviewV2Page";
import { PositionGuardPage } from "./pages/PositionGuardPage";
import { RegimeRadarPage } from "./pages/RegimeRadarPage";
import { ReplayAnalyticsPage } from "./pages/ReplayAnalyticsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { StrategiesPage } from "./pages/StrategiesPage";
import { StrategyDetailPage } from "./pages/StrategyDetailPage";
import { StrategyHealthPage } from "./pages/StrategyHealthPage";
import { StrategyTunerPage } from "./pages/StrategyTunerPage";
import { TradeDnaPage } from "./pages/TradeDnaPage";
import { ActivityPage } from "./pages/ActivityPage";

const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="min-h-screen bg-[var(--bg-canvas)] flex flex-col items-center justify-center gap-4 p-6">
        <VigilWordmark />
        <div className="text-xs font-medium text-[var(--text-muted)] animate-pulse">
          Initializing secure VIGIL intelligence workspace...
        </div>
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
};

export const AppRoutes: React.FC = () => (
  <Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route
      path="/"
      element={
        <ProtectedRoute>
          <Layout />
        </ProtectedRoute>
      }
    >
      <Route index element={<DashboardPage />} />
      <Route path="trade-dna" element={<TradeDnaPage />} />
      <Route path="position-guard" element={<PositionGuardPage />} />
      <Route path="activity" element={<ActivityPage />} />
      <Route path="overview-v2" element={<OverviewV2Page />} />
      <Route path="strategies" element={<StrategiesPage />} />
      <Route path="strategies/:id" element={<StrategyDetailPage />} />
      <Route path="regime" element={<RegimeRadarPage />} />
      <Route path="decay" element={<DecayMeterPage />} />
      <Route path="health" element={<StrategyHealthPage />} />
      <Route path="tuner" element={<StrategyTunerPage />} />
      <Route path="alerts" element={<AlertCentrePage />} />
      <Route path="forensic" element={<ForensicAutopsyPage />} />
      <Route path="replay" element={<ReplayAnalyticsPage />} />
      <Route path="delta" element={<DeltaExchangePage />} />
      <Route path="audit" element={<AuditLogsPage />} />
      <Route path="settings" element={<SettingsPage />} />
    </Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes>
);

export const App: React.FC = () => (
  <ThemeProvider>
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  </ThemeProvider>
);

export default App;
