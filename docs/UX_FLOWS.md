# VIGIL — UX Flows & Stress-Friendly Interface Design

## 1. Visual System
- Warm Ivory ground `#F8F3ED`, Crisp White `#FFFFFF`, Espresso text `#29221E`, Muted Brown `#8B7B70`, Hairline `#EAE0D6`, Primary Burnt Orange `#C66A32`, Deep Brown `#75452F`, Soft Amber `#E9A36B`, Financial Statuses (`#27865B` Healthy, `#E6A23C` Warning, `#D94B43` Critical).
- Tabular numerals (`tabular-nums`) across all prices, P&L values, fill sizes, and risk ratios.
- High-contrast text + icon + explicit text labels on every risk state (never colour alone) and `prefers-reduced-motion` support.

## 2. Primary Navigation (Simplified Under-Stress Layout)
1. **Overview (`/`)** — Exchange readiness, snapshot freshness, open vs. unprotected position count, key Trade DNA metrics, Business Impact card, and primary **Protect Position** CTA.
2. **Trade DNA (`/trade-dna`)** — Guided sync, period/product filters, P&L curve, fee/commission & maker/taker breakdown, instrument table, execution frequency, evidence-backed behavioural insights (showing explicit unsupported badges where contract math does not apply), and recent fills ledger.
3. **Position Guard (`/position-guard`)** — Open positions list with freshness badges and single-click **"Protect this position"** button opening the inline split-pane Protection Review workspace:
   - Visual price ladder (Entry Price, Live Reference Price, Stop Trigger, Take Profit Trigger)
   - Risk inputs (Max Acceptable Loss, Volatility / ATR method, Trigger Method: `mark_price` / `last_traded_price` / `spot_price`, Stop Order Type, Limit Offset)
   - Live R:R ratio, potential loss, potential reward, exposure before/after
   - Prominent **whole-position bracket** disclosure (`POST /v2/orders/bracket` / `PUT /v2/orders/bracket`) and slippage disclaimer (stop trigger != guaranteed fill)
   - Explicit confirmation panel showing instrument, direction, exact SL/TP levels, trigger method, and environment mode (`DRY-RUN` / `TESTNET` / `PRODUCTION`)
   - Post-submission actual exchange confirmation card + state preservation on errors
4. **Activity (`/activity`)** — Chronological event log distinguishing **Simulated / Dry-Run** events from **Actual Exchange** submissions, fill syncs, previews, and errors.
5. **Settings (`/settings`)** — Connection Onboarding / Re-verification wizard, Environment switcher (`india_testnet` / `india_live`), Credential disconnect & purge, Theme switcher (Light / Dark), and Business Impact summary.

*(Legacy `/strategies`, `/regime`, `/decay`, `/health`, `/alerts`, `/forensic`, `/replay`, `/audit` routes remain accessible via a compact secondary menu / Settings tools drawer so no existing features break.)*

## 3. Guided Connection Onboarding Flow
`Welcome -> Choose Environment (Demo/Testnet vs Production) -> Enter Key & Secret -> Verify Read/Trade Permissions -> Sync Initial Trade DNA Fills -> Fetch Live Positions -> Enter Overview`

Responsive breakpoints tested: `1440px` desktop, `1024px` laptop, `768px` tablet, and `390px` mobile.

