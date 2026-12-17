"""
Seeds VIGIL v1.0 with clearly labelled [SYNTHETIC] Indian market demonstration strategies,
runs HMM Regime Radar training, evaluates health & policy, and generates initial replay runs.
"""
from pathlib import Path
import pandas as pd

from backend.api.auth import hash_password
from backend.database.models import Base
from backend.database.repositories import StrategyRepository, UserRepository
from backend.database.schemas import RiskConfig
from backend.database.session import SessionLocal, engine
from backend.ingestion.ingestor import IngestionService
from backend.intelligence.pipeline import StrategyMonitoringPipeline
from backend.replay.engine import HistoricalReplayEngine
from scripts.generate_synthetic_data import export_all_synthetic_scenarios


def seed_demo_data() -> None:
    Base.metadata.create_all(bind=engine)
    synth_dir = Path("data/synthetic")
    if not (synth_dir / "stable_market_short_strangle_market.csv").exists():
        export_all_synthetic_scenarios(synth_dir)

    db = SessionLocal()
    try:
        urepo = UserRepository(db)
        srepo = StrategyRepository(db)
        demo_email = "demo.risk@vigil.local"
        user = urepo.get_by_email(demo_email)
        if not user:
            user = urepo.create(
                email=demo_email,
                full_name="Arjun Mehta (Demo Risk Officer)",
                password_hash=hash_password("VigilDemo#2026"),
                role="risk_manager",
            )

        configs = [
            {
                "identifier": "NIFTY-STRANGLE-ALPHA-SYNTH",
                "name": "NIFTY Short-Strangle Alpha [SYNTHETIC]",
                "description": "Weekly OTM NIFTY short-strangle theta-capture strategy in stable range-bound regime.",
                "instrument": "NIFTY 50",
                "strategy_type": "Options",
                "scenario": "stable_market_short_strangle",
                "risk_config": RiskConfig(max_drawdown_pct=8.0).model_dump(),
                "run_replay": True,
            },
            {
                "identifier": "NIFTY-STRANGLE-REGIME-SYNTH",
                "name": "NIFTY Strangle Regime-Shift [SYNTHETIC]",
                "description": "NIFTY short-strangle exposed to transition into high-volatility India VIX expansion.",
                "instrument": "NIFTY 50",
                "strategy_type": "Options",
                "scenario": "regime_transition",
                "risk_config": RiskConfig(max_drawdown_pct=28.0).model_dump(),
                "run_replay": True,
            },
            {
                "identifier": "BANKNIFTY-DECAY-SYNTH",
                "name": "BANKNIFTY Intraday Decay [SYNTHETIC]",
                "description": "BANK NIFTY intraday mean-reversion experiencing sustained statistical alpha decay.",
                "instrument": "BANK NIFTY",
                "strategy_type": "Index futures",
                "scenario": "strategy_decay",
                "risk_config": RiskConfig(max_drawdown_pct=28.0).model_dump(),
                "run_replay": True,
            },
            {
                "identifier": "NIFTY-DRAWDOWN-BREACH-SYNTH",
                "name": "NIFTY Straddle Hard-Limit [SYNTHETIC]",
                "description": "Demonstrates hard drawdown limit override (>8%) triggering immediate FLATTEN recommendation.",
                "instrument": "NIFTY 50",
                "strategy_type": "Options",
                "scenario": "severe_drawdown",
                "risk_config": RiskConfig(max_drawdown_pct=8.0).model_dump(),
                "run_replay": True,
            },
        ]

        ingestor = IngestionService(db)
        pipeline = StrategyMonitoringPipeline(db)
        replay_engine = HistoricalReplayEngine(db)

        for item in configs:
            existing = srepo.get_by_identifier(item["identifier"])
            if existing:
                continue

            strat = srepo.create(
                owner_id=user.id,
                name=item["name"],
                description=item["description"],
                exchange="NSE",
                instrument=item["instrument"],
                strategy_type=item["strategy_type"],
                timeframe="15m",
                data_provider="SYNTHETIC_NSE",
                monitoring_mode="PAPER",
                strategy_identifier=item["identifier"],
                status="ACTIVE",
                is_synthetic=True,
                risk_config_json=item.get("risk_config") or RiskConfig().model_dump(),
            )

            m_df = pd.read_csv(synth_dir / f"{item['scenario']}_market.csv")
            t_df = pd.read_csv(synth_dir / f"{item['scenario']}_trades.csv")
            e_df = pd.read_csv(synth_dir / f"{item['scenario']}_executions.csv")

            ingestor.ingest_market_dataframe(strat, m_df, user_id=user.id, is_synthetic=True)
            ingestor.ingest_trades_dataframe(strat, t_df, user_id=user.id, is_synthetic=True)
            ingestor.ingest_executions_dataframe(strat, e_df, user_id=user.id)

            pipeline.train_regime_model(strat, train_fraction=0.45, user_id=user.id)
            pipeline.evaluate_strategy(strat, user_id=user.id)

            if item["run_replay"]:
                replay_engine.run_replay(
                    strategy=strat,
                    user_id=user.id,
                    name=f"Baseline Replay — {item['scenario']}",
                    train_ratio=0.4,
                    run_calibration=(item["scenario"] == "strategy_decay"),
                )

        print("VIGIL demo database seeded successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_demo_data()

