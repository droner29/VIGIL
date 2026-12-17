import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, EyeOff, Lock, Moon, ShieldCheck, Sun } from "lucide-react";
import { VigilWordmark } from "../components/VigilBrand";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";

export const LoginPage: React.FC = () => {
  const { login, register, demoLogin } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (mode === "register" && fullName.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register(email, fullName.trim(), password);
      }
      navigate("/");
    } catch (err: any) {
      setError(err?.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemo = async () => {
    setError(null);
    setSubmitting(true);
    try {
      await demoLogin();
      navigate("/");
    } catch (err: any) {
      setError(err?.message || "Demo login failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] flex flex-col justify-center items-center p-4 relative">
      <button
        onClick={toggleTheme}
        className="absolute top-5 right-5 p-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[#C66A32]"
        aria-label="Toggle color theme"
      >
        {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
      </button>

      <div className="w-full max-w-4xl grid grid-cols-1 md:grid-cols-12 panel-card overflow-hidden shadow-card">
        {/* Brand Panel */}
        <div className="md:col-span-5 bg-gradient-to-br from-[#75452F] via-[#8D5236] to-[#C66A32] p-8 text-[#F8F3ED] flex flex-col justify-between">
          <div className="space-y-6">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/15 text-xs font-semibold tracking-wide">
              Runtime Strategy Intelligence
            </div>
            <h1 className="text-3xl font-extrabold tracking-tight">VIGIL</h1>
            <p className="text-sm text-[#F8F3ED]/90 leading-relaxed">
              Your Strategy. Under Watch. Detect statistical decay, market regime shifts, and overnight risk breaches before capital is lost.
            </p>
          </div>

          <div className="space-y-2.5 pt-8 text-xs text-[#F8F3ED]/85">
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-[#E9A36B]" />
              Causal HMM Regime Radar & CUSUM Decay
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-[#E9A36B]" />
              Delta Exchange Live API & Overnight Risk Guard
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-[#E9A36B]" />
              Read-Only Forensic Autopsy & Approval Gates
            </div>
          </div>
        </div>

        {/* Auth Form Panel */}
        <div className="md:col-span-7 p-8 space-y-6 bg-[var(--bg-surface)]">
          <VigilWordmark />

          <div className="grid grid-cols-2 bg-[var(--bg-canvas)] p-1 rounded-xl border border-[var(--border-subtle)]">
            <button
              type="button"
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              className={`py-2 text-xs font-semibold rounded-lg transition-all ${
                mode === "login"
                  ? "bg-[#C66A32] text-white shadow-sm"
                  : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              className={`py-2 text-xs font-semibold rounded-lg transition-all ${
                mode === "register"
                  ? "bg-[#C66A32] text-white shadow-sm"
                  : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div role="alert" className="bg-[#D94B43]/10 border border-[#D94B43]/35 text-[#D94B43] text-xs px-3.5 py-2.5 rounded-xl font-medium">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {mode === "register" && (
              <div>
                <label htmlFor="full-name" className="block text-xs font-medium text-[var(--text-muted)] mb-1.5">
                  Full Name
                </label>
                <input
                  id="full-name"
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Priya Nair"
                  className="input-dark"
                  required
                />
              </div>
            )}

            <div>
              <label htmlFor="email" className="block text-xs font-medium text-[var(--text-muted)] mb-1.5">
                Email Address
              </label>
              <input
                id="email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="risk@desk.in"
                className="input-dark"
                required
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-xs font-medium text-[var(--text-muted)] mb-1.5">
                Password
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  className="input-dark pr-10"
                  required
                />
                <button
                  type="button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-2.5 text-[var(--text-muted)] hover:text-[#C66A32]"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
              <Lock className="h-3.5 w-3.5" />
              {submitting ? "Authenticating..." : mode === "login" ? "Sign In to VIGIL" : "Create Risk Account"}
            </button>
          </form>

          <div className="border-t border-[var(--border-subtle)] pt-4 space-y-2.5">
            <button type="button" onClick={handleDemo} disabled={submitting} className="btn-secondary w-full py-2.5">
              <ShieldCheck className="h-4 w-4 text-[#C66A32]" />
              Local Development Demo Login
            </button>
            <p className="text-[11px] text-[var(--text-muted)] text-center">
              Demo workspace loads seeded strategies & allows live Delta Exchange API inspection in Dry-Run mode.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
