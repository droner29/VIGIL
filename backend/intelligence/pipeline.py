import logging
from pathlib import Path
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from sqlalchemy.orm import Session

from backend.actions.adapter import ActionWorkflowService
from backend.config.settings import get_settings
from backend.database.models import (
    ActionRequest,
    Alert,
    DecayDetectorState,
    HealthSnapshot,
    Incident,
    MarketFeature,
    ModelVersion,
    PolicyDecision,
    RegimePrediction,
    Strategy,
)
from backend.database.repositories import GovernanceRepository, StrategyRepository, TelemetryRepository
from backend.features.engineering import (
    compute_causal_market_features,
    compute_causal_strategy_features,
    summarize_strategy_features,
)
from backend.ingestion.ingestor import IngestionService
from backend.intelligence.health_engine import HealthEvaluation, compute_strategy_health
from backend.models.decay.cusum import NegativeCusumDetector
from backend.models.decay.page_hinkley import NegativePageHinkleyDetector
from backend.models.regime.hmm_radar import RegimeRadarModel
from backend.monitoring.events import event_bus
from backend.monitoring.heartbeat import check_feed_status
from backend.policy.policy_gate import evaluate_policy_gate

logger = logging.getLogger("vigil.pipeline")


class StrategyMonitoringPipeline:
    """Orchestrates S04–S09 + S12 audit/events for a monitored strategy."""

    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.srepo = StrategyRepository(db)
        self.trepo = TelemetryRepository(db)
        self.gov = GovernanceRepository(db)

    def build_market_features(self, strategy: Strategy) -> pd.DataFrame:
        bars = self.trepo.get_market_bars(strategy.id, limit=20000)
        if not bars:
            return pd.DataFrame()

        bars_df = pd.DataFrame(
            [
                {
                    "id": b.id,
                    "timestamp": b.timestamp,
                    "open": b.open,
                    "high": b.high,
                    "low": b.low,
                    "close": b.close,
                    "volume": b.volume,
                    "implied_volatility": b.implied_volatility,
                    "open_interest": b.open_interest,
                    "india_vix": b.india_vix,
                }
                for b in bars
            ]
        )
        feats_df = compute_causal_market_features(bars_df)
        feats_df["market_bar_id"] = bars_df.sort_values("timestamp")["id"].values

        # Replace existing market features cleanly for this strategy
        self.db.query(MarketFeature).filter(MarketFeature.strategy_id == strategy.id).delete()
        for row in feats_df.itertuples(index=False):
            ts = row.timestamp.to_pydatetime() if hasattr(row.timestamp, "to_pydatetime") else row.timestamp
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            mf = MarketFeature(
                strategy_id=strategy.id,
                market_bar_id=str(row.market_bar_id),
                timestamp=ts,
                log_return=float(row.log_return),
                abs_return=float(row.abs_return),
                realized_vol=float(row.realized_vol),
                atr=float(row.atr),
                rsi=float(row.rsi),
                volume_zscore=float(row.volume_zscore),
                ema_diff=float(row.ema_diff),
                trend_strength=float(row.trend_strength),
                iv_change=None if pd.isna(row.iv_change) else float(row.iv_change),
                oi_change=None if pd.isna(row.oi_change) else float(row.oi_change),
                extra_features_json={
                    "india_vix": None if "india_vix" not in feats_df.columns or pd.isna(row.india_vix) else float(row.india_vix)
                },
            )
            self.db.add(mf)
        self.db.commit()
        event_bus.publish_sync("MARKET_FEATURES_UPDATED", strategy.id, {"feature_rows": len(feats_df)})
        return feats_df

    def train_regime_model(
        self,
        strategy: Strategy,
        train_fraction: float = 0.45,
        n_iter: int = 150,
        seed: int = 42,
        user_id: Optional[str] = None,
    ) -> ModelVersion:
        feats_df = self.build_market_features(strategy)
        if len(feats_df) < 20:
            raise ValueError("Need at least 20 market bars to train the Gaussian HMM Regime Radar.")

        n_train = max(20, int(len(feats_df) * train_fraction))
        train_df = feats_df.iloc[:n_train].copy()

        existing_versions = (
            self.db.query(ModelVersion).filter(ModelVersion.strategy_id == strategy.id, ModelVersion.model_type == "HMM").count()
        )
        version = f"hmm_v{existing_versions + 1}"

        model = RegimeRadarModel(n_states=3, n_iter=n_iter, random_state=seed)
        res = model.fit(train_df, self.settings.models_path, strategy.id, version)

        t_start = train_df["timestamp"].iloc[0]
        t_end = train_df["timestamp"].iloc[-1]
        if hasattr(t_start, "to_pydatetime"):
            t_start = t_start.to_pydatetime()
        if hasattr(t_end, "to_pydatetime"):
            t_end = t_end.to_pydatetime()

        latest_hmm = self.trepo.get_latest_model_version(strategy.id, "HMM")
        created_ts = datetime.now(timezone.utc)
        if latest_hmm is not None:
            prev_ts = latest_hmm.created_at.replace(tzinfo=timezone.utc) if latest_hmm.created_at.tzinfo is None else latest_hmm.created_at
            if created_ts <= prev_ts:
                created_ts = prev_ts + timedelta(microseconds=1)

        hmm_mv = ModelVersion(
            strategy_id=strategy.id,
            model_type="HMM",
            version=version,
            artifact_path=res.artifact_path,
            scaler_path=res.scaler_path,
            state_mapping_json={str(k): v for k, v in res.state_mapping.items()},
            converged=res.converged,
            n_iter=res.n_iter,
            log_likelihood=res.log_likelihood,
            state_occupancy_json={**res.state_occupancy, "_total_bars_at_fit": len(feats_df)},
            train_start=t_start,
            train_end=t_end,
            seed=seed,
            created_at=created_ts,
        )
        gmm_mv = ModelVersion(
            strategy_id=strategy.id,
            model_type="GMM",
            version=f"gmm_v{existing_versions + 1}",
            artifact_path=res.gmm_artifact_path,
            scaler_path=res.scaler_path,
            state_mapping_json={str(k): v for k, v in res.gmm_state_mapping.items()},
            converged=True,
            n_iter=n_iter,
            log_likelihood=res.gmm_log_likelihood,
            state_occupancy_json={"_total_bars_at_fit": len(feats_df)},
            train_start=t_start,
            train_end=t_end,
            seed=seed,
            created_at=created_ts,
        )
        self.db.add(hmm_mv)
        self.db.add(gmm_mv)
        self.db.commit()
        self.db.refresh(hmm_mv)

        self.gov.record_audit(
            event_type="MODEL_TRAINED",
            user_id=user_id,
            strategy_id=strategy.id,
            model_version=version,
            details={
                "converged": res.converged,
                "n_iter": res.n_iter,
                "log_likelihood": res.log_likelihood,
                "dataset_hash": res.dataset_hash,
                "evaluation_metrics": res.evaluation_metrics,
                "state_mapping": {str(k): v for k, v in res.state_mapping.items()},
                "state_occupancy": res.state_occupancy,
                "gmm_benchmark_ll": res.gmm_log_likelihood,
            },
        )
        return hmm_mv

    def evaluate_strategy(
        self,
        strategy: Strategy,
        user_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        force_stale_check: bool = False,
    ) -> Dict[str, Any]:
        corr_id = correlation_id or str(uuid.uuid4())
        risk_cfg = strategy.risk_config_json or {}

        # Ensure baseline & features exist if data exists
        ingestor = IngestionService(self.db)
        baseline = ingestor.ensure_baseline(strategy)

        bars = self.trepo.get_market_bars(strategy.id, limit=20000)
        feats_df = self.build_market_features(strategy) if bars else pd.DataFrame()

        # 1. Regime Radar inference (forward-only)
        hmm_mv = self.trepo.get_latest_model_version(strategy.id, "HMM")
        gmm_mv = self.trepo.get_latest_model_version(strategy.id, "GMM")
        trained_bars = (hmm_mv.state_occupancy_json or {}).get("_total_bars_at_fit") if hmm_mv else None
        artifacts_missing = bool(
            hmm_mv is not None
            and (not Path(hmm_mv.artifact_path).exists() or not Path(hmm_mv.scaler_path).exists())
        )
        if len(feats_df) >= 20 and (
            hmm_mv is None
            or artifacts_missing
            or (trained_bars is not None and int(trained_bars) != len(feats_df))
        ):
            hmm_mv = self.train_regime_model(strategy, user_id=user_id)
            gmm_mv = self.trepo.get_latest_model_version(strategy.id, "GMM")

        latest_regime: Optional[RegimePrediction] = None
        prev_latest_regime = self.trepo.get_latest_regime(strategy.id)
        prev_regime_label = prev_latest_regime.predicted_regime if prev_latest_regime else None

        if hmm_mv is not None and not feats_df.empty:
            radar = RegimeRadarModel.load(
                hmm_mv.artifact_path,
                hmm_mv.scaler_path,
                gmm_mv.artifact_path if gmm_mv else None,
            )
            preds_df = radar.forward_filter_probabilities(feats_df)
            vix_map = {b.timestamp.replace(tzinfo=timezone.utc) if b.timestamp.tzinfo is None else b.timestamp: b.india_vix for b in bars}

            self.db.query(RegimePrediction).filter(RegimePrediction.strategy_id == strategy.id).delete()
            for row in preds_df.itertuples(index=False):
                ts = pd.Timestamp(row.timestamp).to_pydatetime()
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                rp = RegimePrediction(
                    strategy_id=strategy.id,
                    model_version_id=hmm_mv.id,
                    timestamp=ts,
                    predicted_regime=str(row.predicted_regime),
                    prob_stable=float(row.prob_stable),
                    prob_transition=float(row.prob_transition),
                    prob_high_vol=float(row.prob_high_vol),
                    realized_vol=float(row.realized_vol),
                    india_vix=vix_map.get(ts),
                    benchmark_gmm_regime=str(row.benchmark_gmm_regime),
                    is_forward_only=True,
                )
                self.db.add(rp)
                latest_regime = rp
            self.db.commit()

            if latest_regime and prev_regime_label and latest_regime.predicted_regime != prev_regime_label:
                event_bus.publish_sync(
                    "REGIME_CHANGED",
                    strategy.id,
                    {"from": prev_regime_label, "to": latest_regime.predicted_regime},
                )

        # 2. Decay Meter (CUSUM + persistent Page-Hinkley)
        trades = self.trepo.get_trades(strategy.id, limit=20000)
        latest_decay: Optional[DecayDetectorState] = None
        strat_summary: Dict[str, Any] = {"rolling_win_rate": None, "drawdown_pct": None, "loss_streak": 0}

        if trades and baseline:
            trades_df = pd.DataFrame([{"timestamp": t.timestamp, "trade_return": t.trade_return} for t in trades])
            strat_feats = compute_causal_strategy_features(trades_df, window=20)
            strat_summary = summarize_strategy_features(strat_feats)

            cusum = NegativeCusumDetector(
                baseline_mean=baseline.baseline_mean_return,
                baseline_std=baseline.baseline_std_return,
                k=float(risk_cfg.get("cusum_k", 0.5)),
                threshold=float(risk_cfg.get("cusum_threshold", 4.0)),
            )
            ph = NegativePageHinkleyDetector(
                delta=float(risk_cfg.get("ph_delta", 0.002)),
                threshold=float(risk_cfg.get("ph_threshold", 0.03)),
            )

            self.db.query(DecayDetectorState).filter(DecayDetectorState.strategy_id == strategy.id).delete()
            for idx, trade in enumerate(trades):
                c_res = cusum.update(trade.trade_return)
                p_res = ph.update(trade.trade_return)
                sf_row = strat_feats.iloc[idx]
                dds = DecayDetectorState(
                    strategy_id=strategy.id,
                    trade_id_ref=trade.id,
                    timestamp=trade.timestamp,
                    standardized_return=c_res.standardized_return,
                    cusum_stat=c_res.cusum_stat,
                    cusum_threshold=c_res.threshold,
                    cusum_alert=c_res.alert,
                    ph_running_mean=p_res.running_mean,
                    ph_stat=p_res.ph_stat,
                    ph_threshold=p_res.threshold,
                    ph_alert=p_res.alert,
                    rolling_win_rate=float(sf_row["rolling_win_rate"]),
                    rolling_mean_return=float(sf_row["rolling_mean_return"]),
                    drawdown_pct=float(sf_row["drawdown_pct"]),
                )
                self.db.add(dds)
                latest_decay = dds
            self.db.commit()

            if latest_decay and (latest_decay.cusum_alert or latest_decay.ph_alert):
                event_bus.publish_sync(
                    "STRATEGY_DECAY_DETECTED",
                    strategy.id,
                    {"cusum_stat": latest_decay.cusum_stat, "ph_stat": latest_decay.ph_stat},
                )

        # 3. Feed Heartbeat Check
        latest_bar_ts = bars[-1].timestamp if bars else None
        feed_status = check_feed_status(
            strategy,
            latest_bar_ts,
            historical_mode_allowed=not force_stale_check,
        )
        data_status = str(feed_status["data_status"])
        if data_status in ("DATA_STALE", "DATA_UNAVAILABLE"):
            event_bus.publish_sync(data_status, strategy.id, {"reason": feed_status["reason"]})

        # 4. Strategy Health Engine
        prev_health = self.trepo.get_latest_health(strategy.id)
        data_as_of = (
            latest_regime.timestamp
            if latest_regime is not None
            else (latest_decay.timestamp if latest_decay is not None else datetime.now(timezone.utc))
        )
        eval_ts = datetime.now(timezone.utc)
        if prev_health is not None:
            prev_ts = prev_health.timestamp.replace(tzinfo=timezone.utc) if prev_health.timestamp.tzinfo is None else prev_health.timestamp
            if eval_ts <= prev_ts:
                eval_ts = prev_ts + timedelta(microseconds=1)
        health_eval: HealthEvaluation = compute_strategy_health(
            risk_config=risk_cfg,
            prob_transition=latest_regime.prob_transition if latest_regime else None,
            prob_high_vol=latest_regime.prob_high_vol if latest_regime else None,
            cusum_stat=latest_decay.cusum_stat if latest_decay else None,
            cusum_threshold=float(risk_cfg.get("cusum_threshold", 4.0)),
            ph_stat=latest_decay.ph_stat if latest_decay else None,
            ph_threshold=float(risk_cfg.get("ph_threshold", 0.03)),
            rolling_win_rate=strat_summary["rolling_win_rate"],
            baseline_win_rate=baseline.baseline_win_rate if baseline else None,
            realized_vol=latest_regime.realized_vol if latest_regime else None,
            india_vix=latest_regime.india_vix if latest_regime else None,
            drawdown_pct=strat_summary["drawdown_pct"],
            loss_streak=int(strat_summary["loss_streak"]),
            exposure_ratio=1.0,
            data_status=data_status,
        )

        snapshot = HealthSnapshot(
            strategy_id=strategy.id,
            timestamp=eval_ts,
            regime_risk=health_eval.regime_risk,
            decay_risk=health_eval.decay_risk,
            volatility_risk=health_eval.volatility_risk,
            drawdown_risk=health_eval.drawdown_risk,
            weighted_risk=health_eval.weighted_risk,
            health_score=health_eval.health_score,
            grade=health_eval.grade,
            hard_limit_breached=health_eval.hard_limit_breached,
            hard_limit_reason=health_eval.hard_limit_reason,
            data_status=data_status,
            model_version=hmm_mv.version if hmm_mv else "untrained",
            baseline_version=baseline.version if baseline else "uninitialized",
            explanation_json={**(health_eval.explanation or {}), "telemetry_as_of": data_as_of.isoformat()},
        )
        self.db.add(snapshot)
        self.db.commit()
        self.db.refresh(snapshot)

        if prev_health and prev_health.grade != snapshot.grade:
            event_bus.publish_sync(
                "HEALTH_GRADE_CHANGED",
                strategy.id,
                {"from": prev_health.grade, "to": snapshot.grade, "score": snapshot.health_score},
            )

        # 5. Deterministic Policy Gate
        recent_decisions = self.gov.list_policy_decisions(strategy.id, limit=1)
        last_dec = recent_decisions[0] if recent_decisions else None
        policy_res = evaluate_policy_gate(
            health=health_eval,
            predicted_regime=latest_regime.predicted_regime if latest_regime else None,
            last_action_at=last_dec.timestamp if last_dec else None,
            last_action_type=last_dec.recommended_action if last_dec else None,
            cooldown_minutes=int(risk_cfg.get("alert_cooldown_minutes", 30)),
        )

        # 6. Incident & Alert Generation
        incident: Optional[Incident] = None
        alert: Optional[Alert] = None
        if policy_res.recommended_action != "MONITOR" or data_status != "OK":
            category, severity = self._classify_incident(health_eval, latest_regime, latest_decay, data_status)
            if not (policy_res.deduplicated and not policy_res.hard_override):
                incident = Incident(
                    strategy_id=strategy.id,
                    category=category,
                    severity=severity,
                    status="OPEN",
                    title=f"{strategy.name}: {category.replace('_', ' ').title()} (Grade {snapshot.grade})",
                    summary=policy_res.reason,
                    health_snapshot_id=snapshot.id,
                    correlation_id=corr_id,
                )
                self.db.add(incident)
                self.db.commit()
                self.db.refresh(incident)

                cooldown_until = None
                if not policy_res.hard_override:
                    cooldown_until = datetime.now(timezone.utc) + timedelta(
                        minutes=int(risk_cfg.get("alert_cooldown_minutes", 30))
                    )
                alert = Alert(
                    strategy_id=strategy.id,
                    incident_id=incident.id,
                    category=category,
                    severity=severity,
                    detection_source="POLICY_GATE" if policy_res.hard_override else "HEALTH_ENGINE",
                    message=policy_res.reason,
                    suppressed=policy_res.cooldown_active and not policy_res.hard_override,
                    cooldown_until=cooldown_until,
                )
                self.db.add(alert)
                self.db.commit()
                self.db.refresh(alert)
                event_bus.publish_sync(
                    "INCIDENT_CREATED",
                    strategy.id,
                    {"incident_id": incident.id, "category": category, "severity": severity},
                )

        policy_row = PolicyDecision(
            strategy_id=strategy.id,
            health_snapshot_id=snapshot.id,
            incident_id=incident.id if incident else None,
            recommended_action=policy_res.recommended_action,
            reason=policy_res.reason,
            hard_override=policy_res.hard_override,
            cooldown_active=policy_res.cooldown_active,
            deduplicated=policy_res.deduplicated,
            rule_trace_json=policy_res.rule_trace,
        )
        self.db.add(policy_row)
        self.db.commit()
        self.db.refresh(policy_row)
        event_bus.publish_sync(
            "POLICY_EVALUATED",
            strategy.id,
            {"action": policy_res.recommended_action, "grade": snapshot.grade},
        )

        # 7. Create Pending Action Request if user approval required
        action_req: Optional[ActionRequest] = None
        if policy_res.requires_approval and not (policy_res.deduplicated and not policy_res.hard_override):
            wf = ActionWorkflowService(self.db)
            idem_key = f"{strategy.id}:{policy_row.id}:{policy_res.recommended_action}"
            action_req = wf.create_action_request(
                strategy=strategy,
                policy_decision=policy_row,
                action_type=policy_res.recommended_action,
                target_size_multiplier=policy_res.target_size_multiplier,
                idempotency_key=idem_key,
                incident_id=incident.id if incident else None,
            )

        logger.info(
            "[pipeline] strategy=%s (%s) instrument=%s bars=%d trades=%d baseline_mean=%.5f baseline_std=%.5f regime=%s cusum=%.3f ph=%.4f dd=%.2f%% health=%.2f grade=%s hard_limit=%s action=%s corr=%s",
            strategy.id,
            strategy.strategy_identifier,
            strategy.instrument,
            len(bars),
            len(trades),
            baseline.baseline_mean_return if baseline else 0.0,
            baseline.baseline_std_return if baseline else 0.0,
            latest_regime.predicted_regime if latest_regime else "NONE",
            latest_decay.cusum_stat if latest_decay else 0.0,
            latest_decay.ph_stat if latest_decay else 0.0,
            strat_summary["drawdown_pct"] or 0.0,
            snapshot.health_score,
            snapshot.grade,
            snapshot.hard_limit_breached,
            policy_res.recommended_action,
            corr_id,
        )

        self.gov.record_audit(
            event_type="STRATEGY_EVALUATED",
            user_id=user_id,
            strategy_id=strategy.id,
            model_version=snapshot.model_version,
            correlation_id=corr_id,
            details={
                "strategy_identifier": strategy.strategy_identifier,
                "instrument": strategy.instrument,
                "bars_count": len(bars),
                "trades_count": len(trades),
                "baseline_version": snapshot.baseline_version,
                "latest_regime": latest_regime.predicted_regime if latest_regime else None,
                "latest_cusum": latest_decay.cusum_stat if latest_decay else None,
                "latest_ph": latest_decay.ph_stat if latest_decay else None,
                "drawdown_pct": strat_summary["drawdown_pct"],
                "health_score": snapshot.health_score,
                "grade": snapshot.grade,
                "recommended_action": policy_res.recommended_action,
                "hard_override": policy_res.hard_override,
                "data_status": data_status,
            },
        )

        return {
            "health_snapshot": snapshot,
            "policy_decision": policy_row,
            "incident": incident,
            "alert": alert,
            "action_request": action_req,
        }

    @staticmethod
    def _classify_incident(
        health: HealthEvaluation,
        regime: Optional[RegimePrediction],
        decay: Optional[DecayDetectorState],
        data_status: str,
    ) -> tuple[str, str]:
        if data_status in ("DATA_STALE", "DATA_UNAVAILABLE"):
            return data_status, "HIGH"
        if health.hard_limit_breached:
            return "DRAWDOWN_BREACH", "CRITICAL"
        if decay and (decay.cusum_alert or decay.ph_alert):
            return "STRATEGY_DECAY", "HIGH" if health.grade in ("D", "E") else "MEDIUM"
        if regime and regime.predicted_regime == "HIGH_VOLATILITY":
            return "REGIME_CHANGE", "HIGH" if health.grade in ("D", "E") else "MEDIUM"
        if health.volatility_risk >= 75.0:
            return "HIGH_VOLATILITY", "MEDIUM"
        return "STRATEGY_DECAY", "MEDIUM"

