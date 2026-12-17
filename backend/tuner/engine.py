"""Deterministic Strategy Tuning Engine & Honest Historical Replay Validator."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backend.database.models import (
    DecayDetectorState,
    ExecutionEvent,
    HealthSnapshot,
    MarketBar,
    RegimePrediction,
    Strategy,
    StrategyBaseline,
    Trade,
)
from backend.database.models_tuner import StrategyConfigProfile
from backend.features.engineering import compute_causal_market_features
from backend.tuner.registry import PARAMETER_REGISTRY, validate_proposed_configuration


@dataclass
class TuningAnalysisResult:
    data_quality_status: str
    confidence_level: str  # HIGH | MEDIUM | LOW | INSUFFICIENT_DATA
    refusal_reason: Optional[str]
    input_snapshot: Dict[str, Any]
    model_versions: Dict[str, Any]
    current_config: Dict[str, Any]
    proposed_config: Dict[str, Any]
    changes: List[Dict[str, Any]]
    what_changes: Dict[str, Any]
    explanation_summary: str
    replay_comparison: Dict[str, Any]
    requires_explicit_approval: bool


def _snap(val: float, spec_key: str) -> Any:
    spec = PARAMETER_REGISTRY[spec_key]
    clamped = max(spec.min_value, min(spec.max_value, float(val)))
    if spec.value_type == "int":
        stepped = round(clamped / max(1, int(spec.step))) * max(1, int(spec.step))
        return int(max(spec.min_value, min(spec.max_value, stepped)))
    step = float(spec.step)
    if step >= 1.0:
        stepped = round(clamped / step) * step
    elif step >= 0.05:
        stepped = round(clamped / step) * step
    else:
        stepped = round(clamped, 4)
    return round(float(max(spec.min_value, min(spec.max_value, stepped))), 4)


def _format_change_entry(
    key: str,
    current_val: Any,
    proposed_val: Any,
    reason: str,
    supporting_metrics: Dict[str, Any],
    expected_risk_effect: str,
    possible_downside: str,
    confidence: str,
    data_quality: str,
    technical_details: str,
) -> Dict[str, Any]:
    spec = PARAMETER_REGISTRY[key]
    if isinstance(current_val, bool) or isinstance(proposed_val, bool):
        abs_change = None
        pct_change = None
    else:
        c_num = float(current_val)
        p_num = float(proposed_val)
        abs_change = round(p_num - c_num, 4)
        pct_change = round(((p_num - c_num) / c_num) * 100.0, 2) if abs(c_num) > 1e-9 else None

    return {
        "parameter": key,
        "category": spec.category,
        "label": spec.label,
        "unit": spec.unit,
        "current_value": current_val,
        "proposed_value": proposed_val,
        "abs_change": abs_change,
        "pct_change": pct_change,
        "reason": reason,
        "supporting_metrics": supporting_metrics,
        "expected_risk_effect": expected_risk_effect,
        "possible_downside": possible_downside,
        "confidence": confidence,
        "data_quality": data_quality,
        "requires_special_approval": spec.requires_special_approval,
        "technical_details": technical_details,
    }


def evaluate_config_with_replay(
    *,
    trades: List[Trade],
    bars: List[MarketBar],
    baseline_config: Dict[str, Any],
    proposed_config: Dict[str, Any],
    slippage_bps: float = 5.0,
    cost_bps: float = 3.0,
    train_ratio: float = 0.4,
) -> Dict[str, Any]:
    """
    Chronological zero-lookahead simulation comparing BASELINE vs. PROPOSED risk config
    across identical historical returns, entry/exit signals, fees, and slippage.
    Models only genuine sizing/loss-halt/cooldown/volatility-scaling effects.
    """
    if len(trades) < 10 or len(bars) < 20:
        return {
            "status": "INSUFFICIENT_HISTORY",
            "is_simulation": True,
            "lookahead_bias": False,
            "note": "Need at least 10 trades and 20 market bars to run comparative historical replay.",
        }

    bars_df = pd.DataFrame(
        [
            {
                "timestamp": b.timestamp.replace(tzinfo=timezone.utc) if b.timestamp.tzinfo is None else b.timestamp,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "india_vix": b.india_vix,
            }
            for b in bars
        ]
    ).sort_values("timestamp").reset_index(drop=True)
    feats_df = compute_causal_market_features(bars_df)
    if "india_vix" in bars_df.columns:
        feats_df["india_vix"] = bars_df["india_vix"]

    sorted_trades = sorted(
        trades,
        key=lambda t: t.timestamp.replace(tzinfo=timezone.utc) if t.timestamp.tzinfo is None else t.timestamp,
    )
    split_idx = max(4, int(len(sorted_trades) * train_ratio))
    split_idx = min(split_idx, len(sorted_trades) - 4)
    eval_trades = sorted_trades[split_idx:]
    feat_ts = pd.to_datetime(feats_df["timestamp"], utc=True)

    # Reference sizing denominator stays identical for both simulations
    ref_notional = max(float(baseline_config.get("max_position_notional", 250000.0)), 1.0)
    ref_qty = max(float(baseline_config.get("max_position_qty", 50.0)), 1.0)
    ref_lev = max(float(baseline_config.get("max_leverage", 5.0)), 1.0)

    def _simulate(cfg: Dict[str, Any]) -> Dict[str, Any]:
        equity = 100.0
        peak = 100.0
        max_dd = 0.0
        max_pos_pct = 0.0
        exposures: List[float] = []
        vol_adj_exposures: List[float] = []
        loss_limit_breaches = 0
        interventions = 0
        constrained_trades = 0
        halted = False
        loss_streak = 0
        cooldown_remaining = 0
        cost_rate = (slippage_bps + cost_bps) / 10000.0
        est_cost_bps = 0.0

        cfg_notional = float(cfg.get("max_position_notional", ref_notional))
        cfg_qty = float(cfg.get("max_position_qty", ref_qty))
        cfg_lev = float(cfg.get("max_leverage", ref_lev))
        cfg_vol_scale = float(cfg.get("volatility_exposure_scale", 0.75))
        cfg_max_dd = float(cfg.get("max_drawdown_pct", 8.0))
        cfg_daily_loss = float(cfg.get("max_daily_loss_pct", 3.0))
        cfg_consec = int(cfg.get("max_consecutive_losses", 4))
        cfg_cooldown_mins = int(cfg.get("recovery_cooldown_minutes", 30))
        cooldown_skip = max(1, round(cfg_cooldown_mins / 45.0)) if cfg_cooldown_mins > 0 else 0

        # Cap static position multiplier relative to baseline (never > 1.0 in replay)
        size_cap = min(1.0, cfg_notional / ref_notional, cfg_qty / ref_qty, cfg_lev / ref_lev)
        day_anchor_eq: Dict[str, float] = {}

        for tr in eval_trades:
            t_ts = pd.Timestamp(tr.timestamp.replace(tzinfo=timezone.utc) if tr.timestamp.tzinfo is None else tr.timestamp)
            valid = feat_ts[feat_ts <= t_ts]
            if len(valid) > 0:
                row = feats_df.iloc[valid.index[-1]]
                rvol = float(row["realized_vol"])
                vix = float(row["india_vix"]) if "india_vix" in row and pd.notna(row["india_vix"]) else None
            else:
                rvol, vix = 0.14, None

            elevated_vol = rvol >= 0.22 or (vix is not None and vix >= 19.0)
            day_key = t_ts.strftime("%Y-%m-%d")
            day_start_eq = day_anchor_eq.setdefault(day_key, equity)
            daily_dd_pct = max(0.0, ((day_start_eq - equity) / max(day_start_eq, 1e-9)) * 100.0)

            if halted or cooldown_remaining > 0 or daily_dd_pct >= cfg_daily_loss:
                mult = 0.0
                constrained_trades += 1
                if cooldown_remaining > 0:
                    cooldown_remaining -= 1
            else:
                mult = size_cap
                if elevated_vol:
                    mult = min(mult, cfg_vol_scale)
                if mult < 0.999:
                    constrained_trades += 1

            raw_ret = float(tr.trade_return)
            net_ret = mult * (raw_ret - cost_rate) if mult > 0 else 0.0
            equity *= 1.0 + net_ret
            peak = max(peak, equity)
            dd = ((peak - equity) / max(peak, 1e-9)) * 100.0
            max_dd = max(max_dd, dd)

            exposures.append(mult * 100.0)
            vol_adj_exposures.append(mult * 100.0 * (rvol / 0.15))
            max_pos_pct = max(max_pos_pct, mult * 100.0)
            if mult > 0:
                est_cost_bps += (slippage_bps + cost_bps) * mult

            if mult > 0:
                loss_streak = (loss_streak + 1) if raw_ret < 0 else 0
                if loss_streak >= cfg_consec:
                    cooldown_remaining = cooldown_skip
                    interventions += 1
                    loss_streak = 0

            if dd >= cfg_max_dd:
                loss_limit_breaches += 1
                if not halted:
                    interventions += 1
                halted = True

        return {
            "max_drawdown_pct": round(max_dd, 2),
            "total_return_pct": round(equity - 100.0, 2),
            "total_exposure_pct": round(float(np.mean(exposures)) if exposures else 0.0, 2),
            "max_position_size_pct": round(max_pos_pct, 2),
            "volatility_adjusted_exposure": round(float(np.mean(vol_adj_exposures)) if vol_adj_exposures else 0.0, 2),
            "loss_limit_breaches": loss_limit_breaches,
            "trading_interruptions": interventions,
            "constrained_positions": constrained_trades,
            "intervention_frequency": interventions,
            "estimated_execution_cost_bps": round(est_cost_bps, 1),
        }

    base_metrics = _simulate(baseline_config)
    prop_metrics = _simulate(proposed_config)
    return {
        "status": "COMPLETED",
        "is_simulation": True,
        "lookahead_bias": False,
        "eval_trades_count": len(eval_trades),
        "train_trades_count": split_idx,
        "slippage_bps": slippage_bps,
        "cost_bps": cost_bps,
        "baseline": base_metrics,
        "proposed": prop_metrics,
        "delta": {
            "drawdown_reduction_pct": round(base_metrics["max_drawdown_pct"] - prop_metrics["max_drawdown_pct"], 2),
            "exposure_reduction_pct": round(base_metrics["total_exposure_pct"] - prop_metrics["total_exposure_pct"], 2),
            "breaches_reduced": base_metrics["loss_limit_breaches"] - prop_metrics["loss_limit_breaches"],
        },
        "disclaimer": (
            "HISTORICAL_REPLAY_SIMULATION: Evaluates only how the risk limits constrain identical historical trades "
            "using chronological data. Entry/exit alpha signals are never modified, and historical reduction does not guarantee future profit."
        ),
    }


def compute_strategy_tuning(
    *,
    strategy: Strategy,
    profile: StrategyConfigProfile,
    baseline: Optional[StrategyBaseline],
    health: Optional[HealthSnapshot],
    regime: Optional[RegimePrediction],
    decay: Optional[DecayDetectorState],
    trades: List[Trade],
    executions: List[ExecutionEvent],
    bars: List[MarketBar],
) -> TuningAnalysisResult:
    """
    Deterministic per-strategy Strategy Tuner.
    Uses ONLY this strategy's baseline, health, regime, decay, execution quality, and supported config schema.
    Refuses high-confidence output if data is missing or stale.
    """
    current_cfg = dict(profile.current_config_json or {})
    supported = list(profile.supported_parameters_json or [])
    supported_set = set(supported)

    data_status = health.data_status if health else "DATA_UNAVAILABLE"
    trade_count = len(trades)
    avg_slippage_bps = (
        round(float(np.mean([abs(float(t.slippage)) * 10000.0 for t in trades[-25:]])), 2) if trades else 0.0
    )
    avg_latency_ms = (
        round(float(np.mean([float(e.latency_ms) for e in executions[-25:]])), 1) if executions else 0.0
    )
    rej_rate_pct = (
        round(
            float(np.mean([1.0 if str(e.event_type).upper() in ("REJECTED", "FAILED") else 0.0 for e in executions[-25:]]) * 100.0),
            2,
        )
        if executions
        else 0.0
    )

    input_snapshot = {
        "strategy_id": strategy.id,
        "strategy_identifier": strategy.strategy_identifier,
        "strategy_name": strategy.name,
        "strategy_type": strategy.strategy_type,
        "instrument": strategy.instrument,
        "timeframe": strategy.timeframe,
        "config_version": profile.config_version,
        "adapter_type": profile.adapter_type,
        "environment": profile.environment,
        "trade_count": trade_count,
        "bars_count": len(bars),
        "baseline_mean_return": round(baseline.baseline_mean_return, 6) if baseline else None,
        "baseline_std_return": round(baseline.baseline_std_return, 6) if baseline else None,
        "baseline_win_rate": round(baseline.baseline_win_rate, 4) if baseline else None,
        "baseline_max_drawdown": round(baseline.baseline_max_drawdown, 2) if baseline else None,
        "health_score": round(health.health_score, 2) if health else None,
        "health_grade": health.grade if health else None,
        "hard_limit_breached": bool(health.hard_limit_breached) if health else False,
        "regime": regime.predicted_regime if regime else None,
        "prob_high_vol": round(regime.prob_high_vol, 4) if regime else None,
        "prob_transition": round(regime.prob_transition, 4) if regime else None,
        "realized_vol": round(regime.realized_vol, 4) if regime else None,
        "india_vix": round(regime.india_vix, 2) if (regime and regime.india_vix is not None) else None,
        "cusum_stat": round(decay.cusum_stat, 3) if decay else None,
        "cusum_alert": bool(decay.cusum_alert) if decay else False,
        "ph_stat": round(decay.ph_stat, 5) if decay else None,
        "ph_alert": bool(decay.ph_alert) if decay else False,
        "current_drawdown_pct": round(decay.drawdown_pct, 2) if decay else 0.0,
        "rolling_win_rate": round(decay.rolling_win_rate, 4) if decay else None,
        "avg_slippage_bps": avg_slippage_bps,
        "avg_latency_ms": avg_latency_ms,
        "rejection_rate_pct": rej_rate_pct,
        "data_status": data_status,
    }
    model_versions = {
        "hmm": health.model_version if health else "untrained",
        "baseline": health.baseline_version if health else "uninitialized",
        "health_engine": "v1.0",
        "tuner_engine": "v1.0",
    }

    # Refuse high-confidence tuning when data is unavailable, stale, or below minimum sample count
    if data_status in ("DATA_UNAVAILABLE", "DATA_STALE") or health is None or baseline is None or trade_count < 5:
        reason = (
            f"Strategy '{strategy.name}' has {data_status} or insufficient history ({trade_count} trades). "
            "VIGIL refuses to generate an unverified high-confidence configuration until fresh telemetry and health evaluation complete."
        )
        return TuningAnalysisResult(
            data_quality_status=data_status,
            confidence_level="INSUFFICIENT_DATA",
            refusal_reason=reason,
            input_snapshot=input_snapshot,
            model_versions=model_versions,
            current_config=current_cfg,
            proposed_config=dict(current_cfg),
            changes=[],
            what_changes={
                "summary": reason,
                "restricts": [],
                "risks_addressed": [],
                "opportunity_tradeoffs": ["No parameter changes generated while telemetry is incomplete or stale."],
                "profitability_disclaimer": "Risk limits cannot compensate for missing telemetry feeds.",
            },
            explanation_summary=reason,
            replay_comparison={
                "status": "SKIPPED_INSUFFICIENT_DATA",
                "is_simulation": True,
                "note": reason,
            },
            requires_explicit_approval=True,
        )

    # Compute strategy-specific severity drivers in [0, 1]
    rvol = float(regime.realized_vol) if regime else 0.14
    vix = float(regime.india_vix) if (regime and regime.india_vix is not None) else 14.0
    p_high = float(regime.prob_high_vol) if regime else 0.05
    p_trans = float(regime.prob_transition) if regime else 0.10
    pred_regime = regime.predicted_regime if regime else "STABLE"

    vol_severity = max(
        0.0,
        min(
            1.0,
            max((rvol - 0.16) / 0.24, (vix - 16.0) / 16.0, health.volatility_risk / 100.0, p_high * 0.9 if pred_regime == "HIGH_VOLATILITY" else 0.0),
        ),
    )
    regime_severity = max(0.0, min(1.0, health.regime_risk / 100.0))
    decay_severity = max(0.0, min(1.0, health.decay_risk / 100.0))
    cur_dd = float(decay.drawdown_pct) if decay else 0.0
    cur_max_dd = float(current_cfg.get("max_drawdown_pct", 8.0))
    dd_utilization = min(2.0, cur_dd / max(cur_max_dd, 0.5))
    dd_breached = bool(health.hard_limit_breached) or cur_dd >= cur_max_dd

    slippage_limit = float(current_cfg.get("max_slippage_bps", 18.0))
    exec_friction = avg_slippage_bps > slippage_limit * 0.75 or rej_rate_pct >= 3.0

    proposed = dict(current_cfg)
    changes: List[Dict[str, Any]] = []
    restricts: List[str] = []
    risks_addressed: List[str] = []
    tradeoffs: List[str] = []

    def _propose(
        key: str,
        target: Any,
        *,
        reason: str,
        metrics: Dict[str, Any],
        effect: str,
        possible_downside: str,
        conf: str,
        tech: str,
        restrict_txt: str,
        risk_txt: str,
        tradeoff_txt: str,
    ) -> None:
        if key not in supported_set or key not in current_cfg:
            return
        old_val = current_cfg[key]
        new_val = bool(target) if PARAMETER_REGISTRY[key].value_type == "bool" else _snap(float(target), key)
        if new_val == old_val:
            return
        # Ensure proposed numeric adjustment obeys hard-limit ceilings if tightening only
        proposed[key] = new_val
        changes.append(
            _format_change_entry(
                key=key,
                current_val=old_val,
                proposed_val=new_val,
                reason=reason,
                supporting_metrics=metrics,
                expected_risk_effect=effect,
                possible_downside=possible_downside,
                confidence=conf,
                data_quality=data_status,
                technical_details=tech,
            )
        )
        restricts.append(restrict_txt)
        risks_addressed.append(risk_txt)
        tradeoffs.append(tradeoff_txt)

    # 1. Volatility & Regime scaling (High-Volatility or verified Transition pressure)
    regime_vol_pressure = (
        pred_regime == "HIGH_VOLATILITY"
        or vol_severity >= 0.35
        or (regime_severity >= 0.50 and health.grade != "A")
        or (pred_regime == "TRANSITION" and (vol_severity >= 0.25 or health.grade not in ("A", "B")))
    )
    if regime_vol_pressure:
        combined_vol = max(vol_severity, regime_severity * 0.85)
        scale_factor = max(0.35, min(0.85, 0.92 - 0.50 * combined_vol))

        if "max_position_notional" in proposed:
            _propose(
                "max_position_notional",
                float(current_cfg["max_position_notional"]) * scale_factor,
                reason=f"Market regime '{pred_regime}' and realized vol {rvol:.2f} (VIX {vix:.1f}) elevate tail-gap exposure.",
                metrics={"regime": pred_regime, "realized_vol": round(rvol, 3), "india_vix": round(vix, 2), "regime_risk": health.regime_risk},
                effect=f"Caps single-position notional to {scale_factor:.0%} of prior ceiling during turbulent regimes.",
                possible_downside="Reduces maximum position capacity and profit potential on large favourable swings.",
                conf="HIGH" if pred_regime == "HIGH_VOLATILITY" else "MEDIUM",
                tech=f"scale_factor = clamp(0.92 - 0.50 * max(vol_sev={vol_severity:.2f}, reg_sev={regime_severity:.2f})) = {scale_factor:.3f}",
                restrict_txt="Caps maximum gross notional capital per open trade.",
                risk_txt="High-volatility adverse price gap and overnight mark-to-market shocks.",
                tradeoff_txt="Full-sized breakouts yield smaller absolute PnL while volatility remains elevated.",
            )

        if "max_position_qty" in proposed:
            _propose(
                "max_position_qty",
                max(1.0, float(current_cfg["max_position_qty"]) * scale_factor),
                reason=f"Contract exposure scaled down to match '{pred_regime}' volatility expansion.",
                metrics={"regime": pred_regime, "realized_vol": round(rvol, 3), "volatility_risk": health.volatility_risk},
                effect="Reduces worst-case adverse tick impact per position.",
                possible_downside="Smaller contract count limits upside during fast directional moves.",
                conf="HIGH" if combined_vol >= 0.5 else "MEDIUM",
                tech=f"target_qty = current_qty * {scale_factor:.3f}",
                restrict_txt="Reduces maximum contract/lot quantity held simultaneously.",
                risk_txt="Gap risk and gamma/vega amplification during regime shifts.",
                tradeoff_txt="Lower trade volume until regime returns to STABLE.",
            )

        if "max_leverage" in proposed and float(current_cfg["max_leverage"]) > 1.5:
            lev_scale = max(0.35, min(0.85, 0.90 - 0.45 * combined_vol))
            _propose(
                "max_leverage",
                max(1.0, float(current_cfg["max_leverage"]) * lev_scale),
                reason=f"Effective leverage capped under {pred_regime} regime to avoid margin liquidation pressure.",
                metrics={"realized_vol": round(rvol, 3), "prob_high_vol": round(p_high, 3)},
                effect="Lowers margin utilization and liquidation proximity during wide intraday swings.",
                possible_downside="Requires higher cash margin per unit exposure; fewer concurrent leveraged plays.",
                conf="HIGH",
                tech=f"lev_scale = {lev_scale:.3f} applied to prior leverage {current_cfg['max_leverage']}x",
                restrict_txt="Lowers maximum allowed effective leverage.",
                risk_txt="Margin squeeze and cascading stop-outs during vol spikes.",
                tradeoff_txt="Reduced capital efficiency in calm recoveries until manually raised.",
            )

        if "volatility_exposure_scale" in proposed:
            target_vscale = max(0.30, min(0.70, 0.78 - 0.40 * combined_vol))
            if target_vscale < float(current_cfg["volatility_exposure_scale"]) - 0.04:
                _propose(
                    "volatility_exposure_scale",
                    target_vscale,
                    reason=f"Tightens automatic volatility throttling factor as HMM P(high_vol) reached {p_high:.0%}.",
                    metrics={"prob_high_vol": round(p_high, 3), "volatility_risk": health.volatility_risk},
                    effect="Automatically trims exposure whenever forward-only HMM detects high-volatility intervals.",
                    possible_downside="Strategy enters smaller positions at volatility regime transitions.",
                    conf="HIGH",
                    tech=f"target_scale = clamp(0.78 - 0.40 * {combined_vol:.2f}) = {target_vscale:.2f}",
                    restrict_txt="Tightens automated exposure multiplier when Regime Radar triggers HIGH_VOLATILITY.",
                    risk_txt="Regime-induced drawdown acceleration.",
                    tradeoff_txt="Delayed re-scaling during rapid V-shaped volatility crush.",
                )

    # 2. Alpha Decay & Statistical Change-Point Controls (CUSUM / Page-Hinkley)
    decay_triggered = bool(decay and (decay.cusum_alert or decay.ph_alert)) or decay_severity >= 0.45
    if decay_triggered:
        if "max_risk_per_trade_pct" in proposed:
            d_scale = max(0.40, min(0.80, 0.85 - 0.42 * decay_severity))
            _propose(
                "max_risk_per_trade_pct",
                float(current_cfg["max_risk_per_trade_pct"]) * d_scale,
                reason="CUSUM / Page-Hinkley detected statistically significant negative return drift vs. historical baseline.",
                metrics={
                    "cusum_stat": round(decay.cusum_stat, 2) if decay else None,
                    "ph_stat": round(decay.ph_stat, 4) if decay else None,
                    "decay_risk": health.decay_risk,
                    "rolling_win_rate": round(decay.rolling_win_rate, 3) if decay else None,
                },
                effect="Reduces capital risked per trade while strategy edge is under statistical drift.",
                possible_downside="Slower equity recovery if the strategy's historical edge returns immediately.",
                conf="HIGH",
                tech=f"decay_risk={health.decay_risk:.1f}, baseline_wr={baseline.baseline_win_rate:.3f}, rolling_wr={decay.rolling_win_rate if decay else 'N/A'}",
                restrict_txt="Shrinks per-trade risk budget while decay alarms are active.",
                risk_txt="Compounding losses from a broken or decaying alpha edge.",
                tradeoff_txt="Smaller individual winning trades even when edge recovers.",
            )

        if "max_consecutive_losses" in proposed and int(current_cfg["max_consecutive_losses"]) > 2:
            target_streak = 2 if decay_severity >= 0.70 else 3
            if target_streak < int(current_cfg["max_consecutive_losses"]):
                _propose(
                    "max_consecutive_losses",
                    target_streak,
                    reason="Sequential drift metrics justify faster circuit-breaking on consecutive losing trades.",
                    metrics={"decay_risk": health.decay_risk, "cusum_alert": bool(decay.cusum_alert) if decay else False},
                    effect="Forces early strategy pause after consecutive losses instead of waiting through prolonged streaks.",
                    possible_downside="May pause strategy during ordinary noisy variance clusters.",
                    conf="HIGH",
                    tech=f"streak_cap = {target_streak} for decay_severity={decay_severity:.2f}",
                    restrict_txt=f"Triggers mandatory pause cooldown after {target_streak} consecutive losses.",
                    risk_txt="Prolonged losing streaks during regime or structural decay.",
                    tradeoff_txt="Temporary missed trades immediately after clustered stop-outs.",
                )

        if "recovery_cooldown_minutes" in proposed:
            target_cd = 120 if decay_severity >= 0.75 else 60
            if target_cd > int(current_cfg["recovery_cooldown_minutes"]):
                _propose(
                    "recovery_cooldown_minutes",
                    target_cd,
                    reason="Extends cooldown after alerts/loss streaks so decaying entries do not immediately churn capital.",
                    metrics={"decay_risk": health.decay_risk, "ph_alert": bool(decay.ph_alert) if decay else False},
                    effect="Breaks high-frequency revenge/churn loss loops under degraded edge.",
                    possible_downside="Strategy waits longer before resuming trading after a pause.",
                    conf="MEDIUM",
                    tech=f"cooldown_minutes escalated from {current_cfg['recovery_cooldown_minutes']}m to {target_cd}m",
                    restrict_txt=f"Enforces {target_cd}-minute cooldown window following circuit-breaker triggers.",
                    risk_txt="Churn slippage and fee burn during unfavourable market phases.",
                    tradeoff_txt="Reduced trading frequency immediately post-cooldown.",
                )

        if "pause_threshold_health" in proposed:
            target_pause = 60.0 if health.grade in ("D", "E") else 55.0
            if target_pause > float(current_cfg["pause_threshold_health"]):
                _propose(
                    "pause_threshold_health",
                    target_pause,
                    reason=f"Current strategy grade '{health.grade}' (score {health.health_score:.1f}) supports raising automated pause sensitivity.",
                    metrics={"health_score": round(health.health_score, 1), "grade": health.grade},
                    effect="Activates protective size-down/pause earlier before health deteriorates into Grade E.",
                    possible_downside="Earlier alerts and pause recommendations when composite health dips into Grade C.",
                    conf="HIGH",
                    tech=f"pause_threshold_health raised to {target_pause}",
                    restrict_txt=f"Requires health score >= {target_pause:.0f} before resuming full unthrottled sizing.",
                    risk_txt="Late detection of multi-factor strategy deterioration.",
                    tradeoff_txt="More frequent protective intervention reviews in borderline Grade C markets.",
                )

        if "max_concurrent_positions" in proposed and int(current_cfg["max_concurrent_positions"]) > 2:
            target_conc = 1 if (dd_breached or health.grade == "E") else 2
            if target_conc < int(current_cfg["max_concurrent_positions"]):
                _propose(
                    "max_concurrent_positions",
                    target_conc,
                    reason="Concentrated risk limits reduce correlated multi-leg losses during statistical decay.",
                    metrics={"decay_risk": health.decay_risk, "grade": health.grade},
                    effect="Caps stacked simultaneous risk exposure to at most 1–2 concurrent positions.",
                    possible_downside="Ignores concurrent signals when maximum open slot count is occupied.",
                    conf="HIGH",
                    tech=f"max_concurrent_positions tightened to {target_conc}",
                    restrict_txt=f"Allows at most {target_conc} open concurrent positions.",
                    risk_txt="Correlated overlapping position losses.",
                    tradeoff_txt="Secondary concurrent signals are skipped.",
                )

    # 3. Drawdown Budget & Hard-Limit Protection
    if dd_breached or dd_utilization >= 0.65:
        hard_dd_factor = 0.45 if dd_breached else max(0.55, 1.0 - 0.35 * dd_utilization)
        if "max_daily_loss_pct" in proposed:
            cap_daily = min(float(current_cfg.get("max_drawdown_pct", 8.0)) * 0.45, float(current_cfg["max_daily_loss_pct"]) * hard_dd_factor)
            _propose(
                "max_daily_loss_pct",
                max(0.5, cap_daily),
                reason=(
                    f"Current drawdown {cur_dd:.2f}% {'breached' if dd_breached else 'approaches'} "
                    f"configured budget ({cur_max_dd:.1f}%)."
                ),
                metrics={"drawdown_pct": round(cur_dd, 2), "configured_max_dd_pct": cur_max_dd, "hard_limit_breached": dd_breached},
                effect="Bounds single-day capital bleed so drawdown budgets cannot be blown in one session.",
                possible_downside="Intraday strategy stops trading sooner on losing sessions even if afternoon mean-reversion follows.",
                conf="HIGH",
                tech=f"dd_utilization={dd_utilization:.2f}; target_daily_loss=min(0.45*max_dd, prior*{hard_dd_factor:.2f})",
                restrict_txt="Tightens maximum allowable single-session loss budget.",
                risk_txt="Runaway single-day drawdown breaches.",
                tradeoff_txt="Halts strategy for the rest of the day on adverse morning volatility.",
            )

        if "max_instrument_exposure" in proposed:
            _propose(
                "max_instrument_exposure",
                max(0.25, float(current_cfg["max_instrument_exposure"]) * hard_dd_factor),
                reason="Drawdown capital preservation requires scaling down base instrument exposure.",
                metrics={"drawdown_pct": round(cur_dd, 2), "drawdown_risk": health.drawdown_risk},
                effect="Directly lowers capital-at-risk per instrument until equity recovers.",
                possible_downside="Drawdown recovery takes proportionally more winning trades at smaller sizing.",
                conf="HIGH",
                tech=f"exposure multiplier scaled by {hard_dd_factor:.2f}",
                restrict_txt="Reduces allowed instrument exposure ratio.",
                risk_txt="Deepening drawdown before recovery or pause confirmation.",
                tradeoff_txt="Slower compounding during initial recovery.",
            )

        # If max_drawdown_pct is still very loose while experiencing large losses, tighten ceiling cleanly;
        # keep invariant max_daily_loss_pct <= max_drawdown_pct intact.
        if dd_breached and cur_max_dd >= 15.0 and "max_drawdown_pct" in proposed:
            tighter_dd = max(8.0, round(cur_max_dd * 0.70, 1))
            if "max_daily_loss_pct" in proposed and proposed["max_daily_loss_pct"] > tighter_dd:
                proposed["max_daily_loss_pct"] = tighter_dd
            _propose(
                "max_drawdown_pct",
                tighter_dd,
                reason="Tightens overly permissive drawdown limit following severe sustained peak-to-trough loss.",
                metrics={"drawdown_pct": round(cur_dd, 2), "prior_limit": cur_max_dd},
                effect="Enforces earlier Grade E hard-limit halt on future drawdowns.",
                possible_downside="Hard flatten trigger activates earlier on sharp pullbacks.",
                conf="HIGH",
                tech=f"prior max_drawdown_pct={cur_max_dd}% tightened by 30% to {tighter_dd}%",
                restrict_txt=f"Enforces stricter hard drawdown halt at {tighter_dd:.1f}%.",
                risk_txt="Unchecked multi-week drawdown expansion.",
                tradeoff_txt="Smaller buffer for deep adverse excursions before flattening.",
            )

        if "max_position_qty" in proposed and "max_position_qty" not in {c["parameter"] for c in changes}:
            _propose(
                "max_position_qty",
                max(1.0, float(current_cfg["max_position_qty"]) * hard_dd_factor),
                reason=f"Drawdown utilization ({dd_utilization:.0%}) warrants defensive position size ceiling.",
                metrics={"drawdown_pct": round(cur_dd, 2), "hard_limit_breached": dd_breached},
                effect="Cuts contract count to preserve remaining risk budget.",
                possible_downside="Smaller size reduces recovery velocity.",
                conf="HIGH",
                tech=f"qty scaled by drawdown factor {hard_dd_factor:.2f}",
                restrict_txt="Caps open contract size during drawdown recovery.",
                risk_txt="Capital exhaustion from oversized recovery bets.",
                tradeoff_txt="Reduced lot size until drawdown heals.",
            )

    # 4. Execution Quality Safeguards
    if exec_friction:
        if "max_slippage_bps" in proposed:
            tight_slip = max(4.0, min(float(current_cfg["max_slippage_bps"]) * 0.75, max(8.0, avg_slippage_bps * 0.90)))
            _propose(
                "max_slippage_bps",
                tight_slip,
                reason=f"Observed execution slippage ({avg_slippage_bps:.1f} bps) or rejection rate ({rej_rate_pct:.1f}%) shows rising transaction drag.",
                metrics={"avg_slippage_bps": avg_slippage_bps, "rejection_rate_pct": rej_rate_pct},
                effect="Blocks orders when book impact exceeds tolerable slippage budget.",
                possible_downside="Limit/passive orders may go unfilled in thin fast-moving books.",
                conf="MEDIUM",
                tech=f"slippage threshold calibrated against rolling 25-trade mean {avg_slippage_bps:.2f} bps",
                restrict_txt=f"Rejects fills exceeding {tight_slip:.0f} bps slippage.",
                risk_txt="Silent fee/slippage erosion eroding net strategy edge.",
                tradeoff_txt="Higher missed-fill rate during low-liquidity spikes.",
            )
        if "max_order_qty" in proposed and "max_position_qty" in proposed:
            target_oqty = min(float(proposed["max_position_qty"]), float(current_cfg["max_order_qty"]) * 0.75)
            _propose(
                "max_order_qty",
                target_oqty,
                reason="Slices orders smaller to reduce market footprint under observed execution slippage.",
                metrics={"avg_slippage_bps": avg_slippage_bps, "avg_latency_ms": avg_latency_ms},
                effect="Lowers per-ticket orderbook impact.",
                possible_downside="Larger parent orders require multiple child slices.",
                conf="MEDIUM",
                tech=f"max_order_qty capped <= min(max_position_qty, 0.75*prior)",
                restrict_txt="Caps single order ticket slice size.",
                risk_txt="Orderbook sweep slippage on thin liquidity.",
                tradeoff_txt="Marginally higher execution latency for multi-slice entries.",
            )

    if "duplicate_order_guard" in proposed and current_cfg.get("duplicate_order_guard") is False:
        _propose(
            "duplicate_order_guard",
            True,
            reason="Enables deterministic idempotency protection preventing duplicate fills on retries.",
            metrics={"rejection_rate_pct": rej_rate_pct},
            effect="Eliminates accidental double-sizing under timeout retries.",
            possible_downside="Requires unique client order identifiers per retry intent.",
            conf="HIGH",
            tech="Boolean safety invariant enforced.",
            restrict_txt="Requires idempotency keys on every submitted order.",
            risk_txt="Accidental double-position exposure during network timeouts.",
            tradeoff_txt="None.",
        )

    # Ensure invariant compliance across proposed dict (especially after combining multiple rules)
    if "max_order_qty" in proposed and "max_position_qty" in proposed:
        if proposed["max_order_qty"] > proposed["max_position_qty"]:
            proposed["max_order_qty"] = proposed["max_position_qty"]
    if "max_daily_loss_pct" in proposed and "max_drawdown_pct" in proposed:
        if proposed["max_daily_loss_pct"] > proposed["max_drawdown_pct"]:
            proposed["max_daily_loss_pct"] = proposed["max_drawdown_pct"]
    if "max_instrument_exposure" in proposed and "max_portfolio_exposure" in proposed:
        if proposed["max_instrument_exposure"] > proposed["max_portfolio_exposure"]:
            proposed["max_portfolio_exposure"] = proposed["max_instrument_exposure"]

    valid, val_errors, normalized_proposed = validate_proposed_configuration(
        proposed,
        supported_parameters=supported,
        instrument=strategy.instrument,
        environment=profile.environment,
        strategy_status=strategy.status,
    )
    if not valid:
        return TuningAnalysisResult(
            data_quality_status=data_status,
            confidence_level="LOW",
            refusal_reason=f"Generated candidate failed strict validation: {'; '.join(val_errors)}",
            input_snapshot=input_snapshot,
            model_versions=model_versions,
            current_config=current_cfg,
            proposed_config=dict(current_cfg),
            changes=[],
            what_changes={
                "summary": "Validation halted candidate settings; no partial configuration emitted.",
                "restricts": [],
                "risks_addressed": [],
                "opportunity_tradeoffs": [],
                "profitability_disclaimer": "Strict schema safety prevented unvalidated settings.",
            },
            explanation_summary=f"Validation errors: {'; '.join(val_errors)}",
            replay_comparison={"status": "SKIPPED_VALIDATION_ERROR", "is_simulation": True},
            requires_explicit_approval=True,
        )

    # Keep changes list aligned strictly with final validated diff
    final_changes = [c for c in changes if normalized_proposed.get(c["parameter"]) != current_cfg.get(c["parameter"])]
    for c in final_changes:
        c["proposed_value"] = normalized_proposed[c["parameter"]]

    if not final_changes:
        summary = (
            f"{strategy.name} is operating within healthy parameters (Grade {health.grade}, score {health.health_score:.1f}, "
            f"regime {pred_regime}, drawdown {cur_dd:.2f}%). No risk tightening changes are warranted."
        )
        what_changes = {
            "summary": summary,
            "restricts": ["No new restrictions needed — existing risk budget aligns with observed volatility and baseline edge."],
            "risks_addressed": ["Avoids unnecessary over-throttling while alpha stability remains intact."],
            "opportunity_tradeoffs": ["Strategy keeps its current position capacity and execution settings unchanged."],
            "profitability_disclaimer": "Maintaining healthy limits does not guarantee future strategy returns.",
        }
    else:
        summary = (
            f"VIGIL analyzed {trade_count} trades, regime '{pred_regime}', health Grade {health.grade} ({health.health_score:.1f}/100), "
            f"and {cur_dd:.2f}% drawdown, proposing {len(final_changes)} targeted risk-limit updates for {strategy.name}."
        )
        what_changes = {
            "summary": summary,
            "restricts": list(dict.fromkeys(restricts)),
            "risks_addressed": list(dict.fromkeys(risks_addressed)),
            "opportunity_tradeoffs": list(dict.fromkeys(tradeoffs)),
            "profitability_disclaimer": (
                "Tightening risk controls aims to bound losses and execution drag; it does not guarantee improved profitability "
                "and may cap upside during sharp favorable breakouts."
            ),
        }

    replay_cmp = evaluate_config_with_replay(
        trades=trades,
        bars=bars,
        baseline_config=current_cfg,
        proposed_config=normalized_proposed,
        slippage_bps=max(2.0, avg_slippage_bps if avg_slippage_bps > 0 else 5.0),
        cost_bps=3.0,
    )

    confidence = "HIGH" if trade_count >= 20 and data_status == "OK" else "MEDIUM"
    return TuningAnalysisResult(
        data_quality_status=data_status,
        confidence_level=confidence,
        refusal_reason=None,
        input_snapshot=input_snapshot,
        model_versions=model_versions,
        current_config=current_cfg,
        proposed_config=normalized_proposed,
        changes=final_changes,
        what_changes=what_changes,
        explanation_summary=summary,
        replay_comparison=replay_cmp,
        requires_explicit_approval=True,
    )

