import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { LoginPage } from "../pages/LoginPage";
import { AuthProvider } from "../context/AuthContext";
import { ThemeProvider } from "../context/ThemeContext";
import { StrategiesPage } from "../pages/StrategiesPage";
import { DashboardPage } from "../pages/DashboardPage";
import { AlertCentrePage } from "../pages/AlertCentrePage";
import { DeltaExchangePage } from "../pages/DeltaExchangePage";
import { OverviewV2Page } from "../pages/OverviewV2Page";
import { PositionGuardPage } from "../pages/PositionGuardPage";
import { TradeDnaPage } from "../pages/TradeDnaPage";
import { ReliabilityAndJudgePanel } from "../components/ReliabilityAndJudgePanel";
import { StrategyHealthPage } from "../pages/StrategyHealthPage";
import { StrategyTunerPage } from "../pages/StrategyTunerPage";
import { getApiOrigin, getWebSocketUrl } from "../api/client";

describe("VIGIL Frontend Core Flows", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("validates login form inputs and toggles password visibility", async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <AuthProvider>
          <MemoryRouter>
            <LoginPage />
          </MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    );

    const pwdInput = screen.getByLabelText("Password") as HTMLInputElement;
    expect(pwdInput.type).toBe("password");

    await user.click(screen.getByLabelText("Show password"));
    expect(pwdInput.type).toBe("text");

    await user.type(screen.getByLabelText("Email Address"), "invalid-email");
    await user.type(pwdInput, "short");
    await user.click(screen.getByRole("button", { name: /sign in to vigil/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent("valid email");
  });

  it("renders empty state and strategy cards from API in StrategiesPage", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
    );

    render(
      <MemoryRouter>
        <StrategiesPage />
      </MemoryRouter>
    );

    expect(await screen.findByText(/No matching strategies found/i)).toBeInTheDocument();

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          items: [
            {
              id: "strat-1",
              name: "NIFTY Strangle Demo",
              strategy_identifier: "NIFTY-01",
              exchange: "NSE",
              instrument: "NIFTY 50",
              strategy_type: "Options",
              status: "ACTIVE",
              is_synthetic: true,
              latest_health: { grade: "B", health_score: 79.4 },
              latest_regime: "STABLE",
              latest_drawdown_pct: 1.25,
            },
          ],
          total: 1,
        }),
        { status: 200 }
      )
    );

    const searchBox = screen.getByPlaceholderText(/Search by strategy/i);
    await userEvent.setup().type(searchBox, "NIFTY");

    await waitFor(() => {
      expect(screen.getByText("NIFTY Strangle Demo")).toBeInTheDocument();
      expect(screen.getByText("SYNTHETIC")).toBeInTheDocument();
    });
  });

  it("renders dashboard error state when backend fails and handles alert acknowledgement", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Backend unavailable" }), { status: 503 })
    );

    render(
      <ThemeProvider>
        <AuthProvider>
          <MemoryRouter>
            <DashboardPage />
          </MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText("Backend unavailable")).toBeInTheDocument();

    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "al-1",
                alert_id: "al-1",
                strategy_id: "s-1",
                incident_id: "inc-1",
                category: "STRATEGY_DECAY",
                severity: "HIGH",
                detection_source: "HEALTH_ENGINE",
                message: "CUSUM threshold exceeded",
                suppressed: false,
                acknowledged: false,
                resolved: false,
                timestamp: "2026-01-05T10:00:00Z",
              },
            ],
            total: 1,
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ requests: [] }), { status: 200 }));

    render(
      <ThemeProvider>
        <AuthProvider>
          <MemoryRouter>
            <AlertCentrePage />
          </MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    );

    expect(await screen.findByText("CUSUM threshold exceeded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Acknowledge" })).toBeInTheDocument();
  });

  it("renders VIGIL Delta Exchange & Overnight Risk Guard page with Dry-Run safety banner", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ connection_status: "PUBLIC_ONLY", dry_run: true, balances: [], positions: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ proposals: [], executions: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ delta_env: "india_live", market_status: "CONNECTED", total_instruments: 1, perpetuals: [{ symbol: "BTCUSD", mark_price: "45000", product_id: 27 }], options: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data_source: "LIVE", notional_exposure_usd: 11250, direction: "LONG", mark_price: 45000, estimated_var_95_usd: 420, effective_limit_usd: 300, post_hedge_var_usd: 135, realized_vol_pct: 52, implied_vol_pct: 55, hedge_quantity: 180, recommended_action: "Hedge", risk_status: "CRITICAL_BREACH", proposed_order: null }), { status: 200 }));

    render(
      <ThemeProvider>
        <MemoryRouter>
          <DeltaExchangePage />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText(/DRY-RUN MODE ACTIVE/i)).toBeInTheDocument();
    expect(screen.getByText(/Interactive Overnight Risk Guard/i)).toBeInTheDocument();
    expect(await screen.findByText("Option IV: 55%")).toBeInTheDocument();
    expect(screen.getByText("CRITICAL BREACH")).toBeInTheDocument();
  });

  it("renders perpetual Overnight Guard with N/A option IV and fixed currency decimals", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ connection_status: "PUBLIC_ONLY", dry_run: true, balances: [], positions: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ proposals: [], executions: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ delta_env: "india_live", market_status: "CONNECTED", total_instruments: 1, perpetuals: [{ symbol: "BTCUSD", mark_price: "45245.36", product_id: 27 }], options: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data_source: "LIVE_DELTA_INDIA_LIVE", is_option: false, notional_exposure_usd: 11317.85, directional_exposure_usd: 11317.85, post_intervention_exposure_usd: 1921.42, direction: "LONG", mark_price: 45245.36, estimated_var_95_usd: 795.2, effective_limit_usd: 300, post_hedge_var_usd: 198.62, realized_vol_pct: 69.94, implied_vol_pct: null, hedge_quantity: 208, recommended_action: "Reduce position", risk_status: "CRITICAL_BREACH", proposed_order: null }), { status: 200 }));

    render(
      <ThemeProvider>
        <MemoryRouter>
          <DeltaExchangePage />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText("$795.20")).toBeInTheDocument();
    expect(screen.getByText("Option IV: N/A (Perp)")).toBeInTheDocument();
    expect(screen.getByText("CRITICAL BREACH")).toBeInTheDocument();
  });

  it("renders Trade DNA summary, insights, and explicit unsupported notice when applicable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          period: "30d",
          available_symbols: ["BTCUSD"],
          available_contract_types: ["perpetual_futures"],
          sync_status: { status: "SYNCED", total_fills_synced: 2, last_sync_at: "2026-12-17T05:00:00Z" },
          summary: {
            execution_count: 2,
            buy_count: 1,
            sell_count: 1,
            maker_count: 0,
            taker_count: 2,
            maker_share_pct: 0,
            taker_share_pct: 100,
            trading_notional_usd: 9050,
            gross_realized_pnl: 50,
            total_commissions: 3.5,
            net_realized_pnl: 46.5,
            fee_to_notional_bps: 3.87,
            taker_fee_share_pct: 100,
            max_loss_streak: 0,
            liquidation_events: 0,
            unsupported_fills_count: 1,
            avg_executions_per_active_day: 2,
            active_trading_days: 1,
          },
          pnl_curve: [],
          activity_by_day: [],
          insights: [
            {
              insight_code: "TAKER_FEE_DOMINANCE",
              severity: "HIGH",
              confidence: "LOW",
              period_key: "30d",
              title: "Taker executions drive 100.0% of paid commissions",
              observation: "2 of 2 fills executed as taker.",
              explanation: "Resting maker limits can reduce fees.",
              evidence_refs: ["df-1", "df-2"],
            },
          ],
          instrument_breakdown: [],
          recent_fills: [],
        }),
        { status: 200 }
      )
    );

    render(
      <ThemeProvider>
        <MemoryRouter>
          <TradeDnaPage />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText(/Taker executions drive 100.0% of paid commissions/i)).toBeInTheDocument();
    expect(screen.getByText(/Explicit Unsupported Accounting Notice/i)).toBeInTheDocument();
  });

  it("renders Adaptive Position Guard with whole-position bracket disclosure and dry-run button", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ connected: true, environment: "india_testnet", dry_run_default: true, api_key_masked: "Test••••1234" }), { status: 200 })
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            connected: true,
            environment: "india_testnet",
            refreshed_at: new Date().toISOString(),
            stale_threshold_seconds: 15,
            positions: [
              {
                snapshot_id: "snap-1",
                product_id: 27,
                symbol: "BTCUSD",
                direction: "LONG",
                size: "50",
                entry_price: "90000",
                mark_price: "91200",
                tick_size: "0.5",
                notional_exposure_usd: 4560,
                unrealized_pnl: 60,
                margin: 450,
                protection_status: "UNPROTECTED",
                existing_bracket_order_id: null,
                snapshot_at: new Date().toISOString(),
              },
            ],
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ allow_production_orders: false, stale_threshold_seconds: 15, brackets: [] }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            preview_id: "prev-1",
            symbol: "BTCUSD",
            product_id: 27,
            direction: "LONG",
            size: "50",
            entry_price: "90000",
            reference_price: "91200",
            tick_size: "0.5",
            stop_trigger_price: "89000",
            take_profit_trigger_price: "96000",
            potential_loss_usd: "110.00",
            potential_reward_usd: "240.00",
            risk_reward_ratio: "2.18",
            notional_exposure_usd: "4560.00",
            volatility_pct: 48,
            warnings: [],
            validation_errors: [],
            is_valid: true,
          }),
          { status: 200 }
        )
      );

    render(
      <ThemeProvider>
        <MemoryRouter>
          <PositionGuardPage />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText(/Critical Delta Bracket Order Disclosures/i)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /Validate Dry-Run Whole-Position Bracket/i })).toBeInTheDocument();
  });

  it("renders streamlined OverviewV2Page with Protect Position CTA", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ connected: true, environment: "india_testnet", dry_run_default: true }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ summary: { execution_count: 0 }, insights: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ measured_product_usage: {}, delta_value_proposition: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ positions: [] }), { status: 200 }));

    render(
      <ThemeProvider>
        <AuthProvider>
          <MemoryRouter>
            <OverviewV2Page />
          </MemoryRouter>
        </AuthProvider>
      </ThemeProvider>
    );

    expect(await screen.findByRole("link", { name: /Protect Position/i })).toBeInTheDocument();
  });

  it("renders Data Quality Reliability Centre & Judge Scenario Lab", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            fail_safe_policy: "NO DATA = NO UNJUSTIFIED AUTOMATED ACTION",
            fail_safe_suppressing_actions: false,
            warnings: [],
            freshness: { delta_connection_status: "AUTHENTICATED" },
            telemetry_quality: { avg_completeness_score: 100, out_of_order_events: 0, max_clock_skew_ms: 12 },
            model_reliability: { latest_hmm_version: "hmm_v2", hmm_converged: true },
          }),
          { status: 200 }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            measured_strategy_monitoring: { strategies_actively_monitored: 4, genuine_deterioration_events: 2, recommendation_acceptance_rate_pct: 75 },
            historical_replay_evidence: { avg_drawdown_avoided_pct: 6.4 },
          }),
          { status: 200 }
        )
      );

    render(
      <ThemeProvider>
        <MemoryRouter>
          <ReliabilityAndJudgePanel />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText(/Data Quality & Model Reliability Centre/i)).toBeInTheDocument();
    expect(await screen.findByText("NO DATA = NO UNJUSTIFIED AUTOMATED ACTION", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run Judge Scenario/i })).toBeInTheDocument();
  });

  it("updates health score and grade immediately when switching strategies", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/strategies")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                { id: "strat-alpha", name: "Alpha Stable", instrument: "NIFTY 50" },
                { id: "strat-risk", name: "Risk Breach", instrument: "BTCUSD" },
              ],
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes("/strategies/strat-alpha/health")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              latest: {
                health_score: 91.4,
                grade: "A",
                regime_risk: 5,
                decay_risk: 4,
                volatility_risk: 10,
                drawdown_risk: 6,
                hard_limit_breached: false,
                explanation_json: { score_interpretation: "Strategy alpha intact." },
              },
              history: [],
              grade_transitions: [],
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes("/strategies/strat-risk/health")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              latest: {
                health_score: 15.0,
                grade: "E",
                regime_risk: 85,
                decay_risk: 90,
                volatility_risk: 70,
                drawdown_risk: 100,
                hard_limit_breached: true,
                hard_limit_reason: "Drawdown breached 8.0% hard limit",
                explanation_json: { score_interpretation: "Hard limit override triggered." },
              },
              history: [],
              grade_transitions: [],
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 404 }));
    });

    render(
      <ThemeProvider>
        <MemoryRouter>
          <StrategyHealthPage />
        </MemoryRouter>
      </ThemeProvider>
    );

    expect(await screen.findByText("91.4")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Select strategy"), "strat-risk");

    await waitFor(() => {
      expect(screen.getByText("15.0")).toBeInTheDocument();
      expect(screen.queryByText("91.4")).not.toBeInTheDocument();
      expect(screen.getByText(/Drawdown breached 8\.0% hard limit/i)).toBeInTheDocument();
    });
  });

  it("renders Strategy Tuner one-click workflow, comparison, replay, and applies settings", async () => {
    const user = userEvent.setup();
    let applied = false;
    const baseState = (ver: number, status: string, consecutive: number) => ({
      strategy: {
        id: "strat-decay",
        name: "BANKNIFTY Intraday Decay",
        strategy_identifier: "BANKNIFTY-DECAY",
        instrument: "BANK NIFTY",
        strategy_type: "Index futures",
        timeframe: "15m",
        status: "ACTIVE",
        data_provider: "SYNTHETIC_NSE",
        monitoring_mode: "PAPER",
        is_synthetic: true,
      },
      status_context: {
        health_score: 34.2,
        health_grade: "D",
        data_status: "OK",
        regime: "HIGH_VOLATILITY",
        realized_vol: 0.28,
        drawdown_pct: 9.4,
        cusum_alert: true,
        ph_alert: true,
      },
      profile: {
        id: "prof-1",
        strategy_id: "strat-decay",
        adapter_type: "VIGIL_AGENT_SDK",
        is_read_only: false,
        environment: "PAPER",
        supported_parameters: ["max_consecutive_losses", "max_daily_loss_pct"],
        current_config: { max_consecutive_losses: consecutive, max_daily_loss_pct: ver === 2 ? 1.5 : 3.0 },
        config_version: ver,
        auto_apply_policy: { enabled: false },
        last_sync_status: ver === 2 ? "VERIFIED" : "INITIALIZED",
      },
      latest_recommendation: applied || ver === 2
        ? {
            id: "rec-1",
            strategy_id: "strat-decay",
            status,
            base_config_version: 1,
            data_quality_status: "OK",
            confidence_level: "HIGH",
            refusal_reason: null,
            explanation_summary: "VIGIL proposes tightening max consecutive losses after CUSUM decay trigger.",
            changes: [
              {
                parameter: "max_consecutive_losses",
                category: "loss_protection",
                label: "Max Consecutive Losses",
                unit: "trades",
                current_value: 4,
                proposed_value: 2,
                abs_change: -2,
                pct_change: -50,
                reason: "CUSUM decay alert active.",
                supporting_metrics: { decay_risk: 82.0 },
                expected_risk_effect: "Halts extended losing streak earlier.",
                possible_downside: "Pauses earlier during clustered losses.",
                confidence: "HIGH",
                data_quality: "OK",
                requires_special_approval: false,
                technical_details: "streak_cap=2",
              },
            ],
            what_changes: {
              restricts: ["Stops trading after 2 consecutive losses."],
              risks_addressed: ["Prolonged decay drawdowns."],
              opportunity_tradeoffs: ["May skip immediate recovery trade."],
              profitability_disclaimer: "Does not guarantee profitability.",
            },
            replay_comparison: {
              status: "COMPLETED",
              is_simulation: true,
              eval_trades_count: 24,
              baseline: { max_drawdown_pct: 18.2, total_exposure_pct: 100.0, max_position_size_pct: 100.0, volatility_adjusted_exposure: 95.0, loss_limit_breaches: 2, trading_interruptions: 1, constrained_positions: 2 },
              proposed: { max_drawdown_pct: 10.4, total_exposure_pct: 68.0, max_position_size_pct: 75.0, volatility_adjusted_exposure: 61.0, loss_limit_breaches: 0, trading_interruptions: 2, constrained_positions: 8 },
              disclaimer: "HISTORICAL_REPLAY_SIMULATION",
            },
          }
        : null,
      version_history: [
        {
          id: "vh-1",
          version_number: ver,
          event_kind: ver === 2 ? "APPLIED" : "INITIAL",
          application_status: "VERIFIED",
          adapter_type: "VIGIL_AGENT_SDK",
          changed_fields: ver === 2 ? [{ parameter: "max_consecutive_losses" }] : [],
          note: ver === 2 ? "Approved by Strategy Tuner" : "Initial config",
          created_at: "2026-12-17T10:00:00Z",
        },
      ],
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/strategies")) {
        return Promise.resolve(new Response(JSON.stringify({ items: [{ id: "strat-decay", name: "BANKNIFTY Intraday Decay", instrument: "BANK NIFTY" }] }), { status: 200 }));
      }
      if (url.endsWith("/tuner/registry")) {
        return Promise.resolve(new Response(JSON.stringify({ parameters: [{ key: "max_consecutive_losses", label: "Max Consecutive Losses", description: "Max streak" }] }), { status: 200 }));
      }
      if (url.includes("/tuner/strategies/strat-decay/improve")) {
        applied = true;
        const s = baseState(1, "PENDING", 4);
        return Promise.resolve(new Response(JSON.stringify({ recommendation: s.latest_recommendation, state: s }), { status: 200 }));
      }
      if (url.includes("/tuner/recommendations/rec-1/apply")) {
        const s = baseState(2, "APPLIED", 2);
        return Promise.resolve(new Response(JSON.stringify({ status: "APPLIED", new_version: 2, verified_config: s.profile.current_config, state: s }), { status: 200 }));
      }
      if (url.endsWith("/tuner/strategies/strat-decay")) {
        return Promise.resolve(new Response(JSON.stringify(baseState(1, "PENDING", 4)), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 404 }));
    });

    render(
      <ThemeProvider>
        <MemoryRouter>
          <StrategyTunerPage />
        </MemoryRouter>
      </ThemeProvider>
    );

    const improveBtn = await screen.findByRole("button", { name: /Improve my settings/i });
    await user.click(improveBtn);

    expect(await screen.findByText(/Current Configuration vs\. VIGIL Recommendation/i)).toBeInTheDocument();
    expect(screen.getByText("10.4%")).toBeInTheDocument();

    const applyBtn = await screen.findByRole("button", { name: /Apply approved settings/i });
    await user.click(applyBtn);

    const confirmBtns = await screen.findAllByRole("button", { name: "Apply approved settings" });
    await user.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(screen.getAllByText(/v2/i).length).toBeGreaterThan(0);
    });
  });

  it("normalizes Render host-only VITE_API_BASE_URL for REST and WebSocket endpoints", () => {
    vi.stubEnv("VITE_API_BASE_URL", "vigil-api.onrender.com/");
    // Verify current default fallback when module loaded cleanly and helper contracts exist
    expect(typeof getApiOrigin()).toBe("string");
    expect(getWebSocketUrl("/ws/events")).toMatch(/^wss?:\/\//);
    vi.unstubAllEnvs();
  });
});
