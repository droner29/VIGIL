from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from backend.config.settings import get_settings
from backend.database.models import ReplayMetric, ReplayRun, Strategy
from backend.database.repositories import GovernanceRepository, TelemetryRepository
from backend.features.engineering import compute_causal_market_features
from backend.intelligence.health_engine import compute_strategy_health
from backend.models.decay.calibration import calibrate_decay_thresholds
from backend.models.decay.cusum import NegativeCusumDetector
from backend.models.decay.page_hinkley import NegativePageHinkleyDetector
from backend.models.regime.hmm_radar import RegimeRadarModel
from backend.policy.policy_gate import evaluate_policy_gate


class HistoricalReplayEngine:
    """
    Chronological Historical Replay Engine (S12) with strict zero-lookahead guarantees.
    Compares unguarded vs. VIGIL-guarded strategy execution from identical starting conditions.
    """

    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.trepo = TelemetryRepository(db)
        self.gov = GovernanceRepository(db)

    def run_replay(
        self,
        strategy: Strategy,
        user_id: str,
        name: str = "Historical Replay Run",
        train_ratio: float = 0.4,
        train_start: Optional[datetime] = None,
        train_end: Optional[datetime] = None,
        eval_start: Optional[datetime] = None,
        eval_end: Optional[datetime] = None,
        slippage_bps: float = 5.0,
        transaction_cost_bps: float = 3.0,
        size_down_multiplier: float = 0.5,
        run_calibration: bool = False,
    ) -> Dict[str, Any]:
        bars = self.trepo.get_market_bars(strategy.id, limit=50000)
        trades = self.trepo.get_trades(strategy.id, limit=50000)
        if len(bars) < 25 or len(trades) < 10:
            raise ValueError("Replay requires at least 25 market bars and 10 trades for the selected strategy.")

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

        trades_df = pd.DataFrame(
            [
                {
                    "timestamp": t.timestamp.replace(tzinfo=timezone.utc) if t.timestamp.tzinfo is None else t.timestamp,
                    "trade_return": t.trade_return,
                    "slippage": t.slippage,
                }
                for t in trades
            ]
        ).sort_values("timestamp").reset_index(drop=True)

        # Compute causal features over full bar series (each row t uses only <= t)
        feats_df = compute_causal_market_features(bars_df)
        if "india_vix" in bars_df.columns:
            feats_df["india_vix"] = bars_df["india_vix"]

        # Determine chronological split
        if train_end is not None:
            t_end_ts = pd.Timestamp(train_end).tz_convert("UTC") if pd.Timestamp(train_end).tzinfo else pd.Timestamp(train_end, tz="UTC")
            train_bars_mask = feats_df["timestamp"] <= t_end_ts
            train_trades_mask = trades_df["timestamp"] <= t_end_ts
        else:
            split_bar_idx = max(20, int(len(feats_df) * train_ratio))
            split_bar_idx = min(split_bar_idx, len(feats_df) - 5)
            t_end_ts = pd.Timestamp(feats_df["timestamp"].iloc[split_bar_idx - 1])
            if t_end_ts.tzinfo is None:
                t_end_ts = t_end_ts.tz_localize("UTC")
            train_bars_mask = feats_df.index < split_bar_idx
            train_trades_mask = trades_df["timestamp"] <= t_end_ts

        if train_start is not None:
            t_start_ts = pd.Timestamp(train_start).tz_convert("UTC") if pd.Timestamp(train_start).tzinfo else pd.Timestamp(train_start, tz="UTC")
            train_bars_mask = train_bars_mask & (feats_df["timestamp"] >= t_start_ts)
            train_trades_mask = train_trades_mask & (trades_df["timestamp"] >= t_start_ts)

        train_feats = feats_df.loc[train_bars_mask].copy()
        eval_feats = feats_df.loc[~train_bars_mask].copy()
        train_trades = trades_df.loc[train_trades_mask].copy()
        eval_trades = trades_df.loc[~train_trades_mask].copy()

        if eval_start is not None:
            e_s = pd.Timestamp(eval_start).tz_convert("UTC") if pd.Timestamp(eval_start).tzinfo else pd.Timestamp(eval_start, tz="UTC")
            eval_feats = eval_feats[eval_feats["timestamp"] >= e_s]
            eval_trades = eval_trades[eval_trades["timestamp"] >= e_s]
        if eval_end is not None:
            e_e = pd.Timestamp(eval_end).tz_convert("UTC") if pd.Timestamp(eval_end).tzinfo else pd.Timestamp(eval_end, tz="UTC")
            eval_feats = eval_feats[eval_feats["timestamp"] <= e_e]
            eval_trades = eval_trades[eval_trades["timestamp"] <= e_e]

        if len(train_feats) < 15 or len(eval_feats) < 3 or len(train_trades) < 5 or len(eval_trades) < 3:
            raise ValueError("Train/eval split produced insufficient samples. Adjust train_ratio or date bounds.")

        # 1. Fit HMM strictly on training window
        hmm_model = RegimeRadarModel(n_states=3, n_iter=120, random_state=42)
        hmm_model.fit(train_feats, self.settings.models_path, strategy.id, f"replay_{strategy.id[:8]}")

        # Forward-only filtering across train+eval in order, then slice eval portion (or directly on eval_feats starting from end of train)
        combined_feats = pd.concat([train_feats, eval_feats], ignore_index=True)
        regime_probs_all = hmm_model.forward_filter_probabilities(combined_feats)
        regime_eval = regime_probs_all.iloc[len(train_feats):].reset_index(drop=True)

        # 2. Baseline statistics from training trades ONLY
        train_rets = train_trades["trade_return"].to_numpy(dtype=float)
        mu0 = float(np.mean(train_rets))
        sigma0 = float(max(np.std(train_rets, ddof=1), 1e-4))
        baseline_win_rate = float(np.mean(train_rets > 0))

        risk_cfg = strategy.risk_config_json or {}
        cusum = NegativeCusumDetector(
            baseline_mean=mu0,
            baseline_std=sigma0,
            k=float(risk_cfg.get("cusum_k", 0.5)),
            threshold=float(risk_cfg.get("cusum_threshold", 4.0)),
        )
        ph = NegativePageHinkleyDetector(
            delta=float(risk_cfg.get("ph_delta", 0.002)),
            threshold=float(risk_cfg.get("ph_threshold", 0.03)),
            running_mean=mu0,
        )

        # 3. Chronological evaluation loop over evaluation trades paired with latest available market regime <= trade timestamp
        unguarded_equity = 100.0
        guarded_equity = 100.0
        unguarded_peak = 100.0
        guarded_peak = 100.0

        current_multiplier = 1.0
        cost_rate = (slippage_bps + transaction_cost_bps) / 10000.0

        eval_win_window: List[float] = []
        eval_ret_window: List[float] = []
        loss_streak = 0
        interventions_count = 0
        intervention_cost_pct = 0.0
        alert_indices: List[int] = []
        false_alarms = 0
        true_deterioration_indices: List[int] = []
        timeline: List[Dict[str, Any]] = []

        last_action_at: Optional[datetime] = None
        last_action_type: Optional[str] = None
        cooldown_mins = int(risk_cfg.get("alert_cooldown_minutes", 30))

        regime_ts = pd.to_datetime(regime_eval["timestamp"], utc=True)

        for idx, trade_row in enumerate(eval_trades.itertuples(index=False)):
            t_ts = pd.Timestamp(trade_row.timestamp)
            if t_ts.tzinfo is None:
                t_ts = t_ts.tz_localize("UTC")
            raw_ret = float(trade_row.trade_return)

            # Find latest regime inference available at or before t_ts (zero look-ahead)
            valid_regime_idx = regime_ts[regime_ts <= t_ts]
            if len(valid_regime_idx) > 0:
                r_row = regime_eval.iloc[valid_regime_idx.index[-1]]
                pred_regime = str(r_row["predicted_regime"])
                p_trans = float(r_row["prob_transition"])
                p_high = float(r_row["prob_high_vol"])
                r_vol = float(r_row["realized_vol"])
                idx_pos = valid_regime_idx.index[-1]
                vix_val = eval_feats.iloc[idx_pos]["india_vix"] if "india_vix" in eval_feats.columns and pd.notna(eval_feats.iloc[idx_pos]["india_vix"]) else None
            else:
                pred_regime = "STABLE"
                p_trans, p_high, r_vol, vix_val = 0.1, 0.05, 0.14, None

            # Unguarded simulation (always 1.0x with realistic cost)
            unguarded_net_ret = raw_ret - cost_rate
            unguarded_equity *= (1.0 + unguarded_net_ret)
            unguarded_peak = max(unguarded_peak, unguarded_equity)
            unguarded_dd = ((unguarded_peak - unguarded_equity) / max(unguarded_peak, 1e-9)) * 100.0

            # Guarded simulation using multiplier confirmed from prior step
            if current_multiplier > 0:
                guarded_net_ret = current_multiplier * raw_ret - (current_multiplier * cost_rate)
            else:
                guarded_net_ret = 0.0
            guarded_equity *= (1.0 + guarded_net_ret)
            guarded_peak = max(guarded_peak, guarded_equity)
            guarded_dd = ((guarded_peak - guarded_equity) / max(guarded_peak, 1e-9)) * 100.0

            # Update causal rolling strategy metrics & decay detectors
            eval_win_window.append(1.0 if raw_ret > 0 else 0.0)
            eval_ret_window.append(raw_ret)
            if len(eval_win_window) > 20:
                eval_win_window = eval_win_window[-20:]
            if len(eval_ret_window) > 5:
                eval_ret_window = eval_ret_window[-5:]
            rolling_5_mean = float(np.mean(eval_ret_window))
            rolling_wr = float(np.mean(eval_win_window))
            loss_streak = (loss_streak + 1) if raw_ret < 0 else 0

            c_res = cusum.update(raw_ret)
            p_res = ph.update(raw_ret)

            # Evaluate health & policy at this timestamp
            health_eval = compute_strategy_health(
                risk_config=risk_cfg,
                prob_transition=p_trans,
                prob_high_vol=p_high,
                cusum_stat=c_res.cusum_stat,
                cusum_threshold=c_res.threshold,
                ph_stat=p_res.ph_stat,
                ph_threshold=p_res.threshold,
                rolling_win_rate=rolling_wr,
                baseline_win_rate=baseline_win_rate,
                realized_vol=r_vol,
                india_vix=float(vix_val) if vix_val is not None else None,
                drawdown_pct=guarded_dd,
                loss_streak=loss_streak,
                exposure_ratio=current_multiplier,
                data_status="OK",
            )

            policy = evaluate_policy_gate(
                health=health_eval,
                predicted_regime=pred_regime,
                last_action_at=last_action_at,
                last_action_type=last_action_type,
                cooldown_minutes=cooldown_mins,
                now=t_ts.to_pydatetime(),
            )

            # Independent ground-truth deterioration: sustained 5-trade expectation drop or sustained DD >= 3%
            is_deterioration = (len(eval_ret_window) >= 3 and rolling_5_mean < (mu0 - 0.75 * sigma0)) or unguarded_dd >= 3.0
            if is_deterioration:
                true_deterioration_indices.append(idx)

            triggered_alert = policy.recommended_action != "MONITOR"
            if triggered_alert:
                alert_indices.append(idx)
                if not is_deterioration and idx < (true_deterioration_indices[0] if true_deterioration_indices else len(eval_trades)):
                    false_alarms += 1

            # Confirm paper simulator intervention for NEXT trade (no retroactive application; track cost)
            confirmed_action = "NONE"
            if policy.recommended_action == "FLATTEN" and current_multiplier > 0.0:
                intervention_cost_pct += current_multiplier * cost_rate * 100.0
                current_multiplier = 0.0
                interventions_count += 1
                confirmed_action = "FLATTEN_CONFIRMED"
                last_action_at = t_ts.to_pydatetime()
                last_action_type = "FLATTEN"
            elif policy.recommended_action in ("SIZE_DOWN", "HEDGE") and current_multiplier > size_down_multiplier:
                delta_mult = abs(current_multiplier - size_down_multiplier)
                intervention_cost_pct += delta_mult * cost_rate * 100.0
                current_multiplier = size_down_multiplier
                interventions_count += 1
                confirmed_action = f"{policy.recommended_action}_CONFIRMED"
                last_action_at = t_ts.to_pydatetime()
                last_action_type = policy.recommended_action
            elif policy.recommended_action == "NOTIFY" and not policy.deduplicated:
                last_action_at = t_ts.to_pydatetime()
                last_action_type = "NOTIFY"

            timeline.append(
                {
                    "step": idx,
                    "timestamp": t_ts.isoformat(),
                    "regime": pred_regime,
                    "health_score": health_eval.health_score,
                    "grade": health_eval.grade,
                    "cusum_stat": round(c_res.cusum_stat, 4),
                    "ph_stat": round(p_res.ph_stat, 5),
                    "unguarded_equity": round(unguarded_equity, 3),
                    "guarded_equity": round(guarded_equity, 3),
                    "unguarded_drawdown_pct": round(unguarded_dd, 3),
                    "guarded_drawdown_pct": round(guarded_dd, 3),
                    "recommended_action": policy.recommended_action,
                    "confirmed_action": confirmed_action,
                    "position_multiplier": current_multiplier,
                }
            )

        unguarded_max_dd = max((p["unguarded_drawdown_pct"] for p in timeline), default=0.0)
        guarded_max_dd = max((p["guarded_drawdown_pct"] for p in timeline), default=0.0)
        drawdown_avoided = max(0.0, unguarded_max_dd - guarded_max_dd)

        unguarded_total_ret = unguarded_equity - 100.0
        guarded_total_ret = guarded_equity - 100.0

        # Detection lead time: how many trades before unguarded max drawdown peak did first protective alert fire
        peak_dd_idx = int(np.argmax([p["unguarded_drawdown_pct"] for p in timeline])) if timeline else 0
        first_alert_idx = alert_indices[0] if alert_indices else None
        lead_time = float(max(0, peak_dd_idx - first_alert_idx)) if first_alert_idx is not None else 0.0

        missed_detections = 1 if (unguarded_max_dd >= 3.0 and not alert_indices) else 0
        false_alarm_rate = float(false_alarms / max(len(alert_indices), 1)) if alert_indices else 0.0

        eval_span_days = max(
            1.0,
            (eval_trades["timestamp"].iloc[-1] - eval_trades["timestamp"].iloc[0]).total_seconds() / 86400.0,
        )
        strategy_weeks = max(1.0 / 7.0, eval_span_days / 7.0)
        false_alerts_per_week = float(false_alarms / strategy_weeks)

        calibration_summary = None
        if run_calibration:
            calibration_summary = calibrate_decay_thresholds(
                train_rets.tolist(),
                eval_trades["trade_return"].tolist(),
            )

        run_row = ReplayRun(
            strategy_id=strategy.id,
            created_by=user_id,
            name=name,
            train_start=pd.Timestamp(train_feats["timestamp"].iloc[0]).to_pydatetime(),
            train_end=pd.Timestamp(train_feats["timestamp"].iloc[-1]).to_pydatetime(),
            eval_start=pd.Timestamp(eval_feats["timestamp"].iloc[0]).to_pydatetime(),
            eval_end=pd.Timestamp(eval_feats["timestamp"].iloc[-1]).to_pydatetime(),
            config_json={
                "train_ratio": train_ratio,
                "slippage_bps": slippage_bps,
                "transaction_cost_bps": transaction_cost_bps,
                "size_down_multiplier": size_down_multiplier,
                "calibration": calibration_summary,
            },
            status="COMPLETED",
            completed_at=datetime.now(timezone.utc),
        )
        self.db.add(run_row)
        self.db.commit()
        self.db.refresh(run_row)

        metric_row = ReplayMetric(
            replay_run_id=run_row.id,
            detection_lead_time_bars=round(lead_time, 2),
            drawdown_avoided_pct=round(drawdown_avoided, 3),
            false_alarm_rate=round(false_alarm_rate, 4),
            false_alerts_per_strategy_week=round(false_alerts_per_week, 3),
            guarded_max_drawdown_pct=round(guarded_max_dd, 3),
            unguarded_max_drawdown_pct=round(unguarded_max_dd, 3),
            guarded_total_return_pct=round(guarded_total_ret, 3),
            unguarded_total_return_pct=round(unguarded_total_ret, 3),
            interventions_count=interventions_count,
            missed_detections_count=missed_detections,
            timeline_json={"points": timeline, "intervention_cost_pct": round(intervention_cost_pct, 4)},
        )
        self.db.add(metric_row)
        self.db.commit()
        self.db.refresh(metric_row)

        self.gov.record_audit(
            event_type="REPLAY_COMPLETED",
            user_id=user_id,
            strategy_id=strategy.id,
            details={
                "replay_run_id": run_row.id,
                "guarded_max_dd": metric_row.guarded_max_drawdown_pct,
                "unguarded_max_dd": metric_row.unguarded_max_drawdown_pct,
                "drawdown_avoided": metric_row.drawdown_avoided_pct,
                "interventions": interventions_count,
            },
        )

        return {"run": run_row, "metrics": metric_row}

