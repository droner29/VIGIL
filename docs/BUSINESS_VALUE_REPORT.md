# VIGIL 1.0 — Business Value Report for Delta Exchange

## 1. Category Differentiation
Delta Exchange actively develops strategy creation and backtesting workflows. **VIGIL targets the orthogonal post-deployment operational layer**: runtime monitoring, statistical edge decay detection, market regime classification, deterministic risk gating, and controlled protection once an algorithm is live.

## 2. Zero Infrastructure Requirement for Delta
- Delta deploys **zero** servers, databases, ML pipelines, or queues.
- VIGIL runs standalone against Delta's existing REST APIs (`/v2/products`, `/v2/tickers`, `/v2/positions/margined`, `/v2/orders`, `/v2/fills`, `/v2/orders/bracket`).

## 3. Measured vs. Replay vs. Commercial Framing

| Metric Category | Basis | What VIGIL Reports |
| :--- | :--- | :--- |
| Connected strategies, actively monitored strategies, health alerts, decay events, recommendations, approval rate, executed actions, API adoption | **Measured Telemetry** | Real SQLite DB counts scoped per user/workspace (`/api/v1/business-impact`) |
| Detection lead time, guarded vs. unguarded max drawdown, return differential, intervention costs, false-alert rate | **Historical Counterfactual Replay** | Derived strictly by `HistoricalReplayEngine` from identical market/trade series (`[HISTORICAL SIMULATION]`) |
| API retention / volume resilience hypothesis | **Non-Guaranteed Qualitative Hypothesis** | Helping algo traders cut unmonitored regime blowups lowers account wipeout churn and encourages structured use of Delta risk/bracket APIs |

*Commercial impact metrics never fabricate projected percentage lifts in Delta Exchange revenue.*

