"""Evidence-grounded behavioural insight generation for Trade DNA."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.database.models_delta import DeltaFill, TradeInsight


def generate_and_persist_insights(
    db: Session,
    user_id: str,
    summary_payload: Dict[str, Any],
    connection_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Derive deterministic, evidence-backed trader insights without inventing causes or guaranteeing profit."""
    summary = summary_payload.get("summary", {})
    n = int(summary.get("execution_count", 0))
    period = str(summary_payload.get("period", "30d"))

    if n == 0:
        return []

    fills = (
        db.query(DeltaFill)
        .filter(DeltaFill.user_id == user_id)
        .order_by(DeltaFill.executed_at_us.desc())
        .limit(200)
        .all()
    )

    insights: List[Dict[str, Any]] = []
    confidence = "HIGH" if n >= 20 else ("MEDIUM" if n >= 6 else "LOW")

    # 1. Taker fee concentration
    taker_fee_share = float(summary.get("taker_fee_share_pct", 0.0))
    total_fees = float(summary.get("total_commissions", 0.0))
    if total_fees > 0 and taker_fee_share >= 65.0:
        taker_refs = [f.exchange_fill_id for f in fills if f.role.lower() == "taker"][:8]
        insights.append(
            {
                "insight_code": "TAKER_FEE_DOMINANCE",
                "category": "COSTS",
                "severity": "HIGH" if taker_fee_share >= 80.0 else "MEDIUM",
                "confidence": confidence,
                "period_key": period,
                "title": f"Taker executions drive {taker_fee_share:.1f}% of paid commissions",
                "observation": f"{summary.get('taker_count', 0)} of {n} fills executed as taker orders, accounting for {taker_fee_share:.1f}% of ${total_fees:,.2f} in total fees.",
                "explanation": "Aggressive taker entries and market exits incur higher fee rates than resting maker limit orders. Reviewing whether non-urgent entries or take-profit targets can rest on the book may lower fee drag, though limit fills are not guaranteed.",
                "metrics": {
                    "taker_count": summary.get("taker_count", 0),
                    "maker_count": summary.get("maker_count", 0),
                    "taker_fee_share_pct": taker_fee_share,
                    "total_commissions": total_fees,
                },
                "evidence_refs": taker_refs,
            }
        )

    # 2. Instrument fee or loss concentration
    instruments = summary_payload.get("instrument_breakdown", [])
    if len(instruments) >= 2 and total_fees > 0:
        top_fee_inst = max(instruments, key=lambda x: x["fees"])
        share = (top_fee_inst["fees"] / total_fees) * 100.0 if total_fees > 0 else 0.0
        if share >= 55.0:
            refs = [f.exchange_fill_id for f in fills if f.symbol == top_fee_inst["symbol"]][:8]
            insights.append(
                {
                    "insight_code": "INSTRUMENT_COST_CONCENTRATION",
                    "category": "PRODUCT_CONCENTRATION",
                    "severity": "MEDIUM",
                    "confidence": confidence,
                    "period_key": period,
                    "title": f"{top_fee_inst['symbol']} accounts for {share:.1f}% of total fees",
                    "observation": f"{top_fee_inst['symbol']} generated {top_fee_inst['executions']} executions and ${top_fee_inst['fees']:,.2f} in commissions during the selected window.",
                    "explanation": "A single contract drives the majority of execution friction. Position sizing and turnover cadence in this instrument strongly influence net outcomes.",
                    "metrics": {
                        "symbol": top_fee_inst["symbol"],
                        "fee_share_pct": round(share, 1),
                        "symbol_fees": top_fee_inst["fees"],
                        "symbol_net_pnl": top_fee_inst["net_pnl"],
                    },
                    "evidence_refs": refs,
                }
            )

    # 3. Loss streak / concentrated losses
    max_streak = int(summary.get("max_loss_streak", 0))
    if max_streak >= 3:
        neg_refs = [f.exchange_fill_id for f in fills if (f.net_pnl is not None and f.net_pnl < 0)][:8]
        insights.append(
            {
                "insight_code": "CONSECUTIVE_LOSS_STREAK",
                "category": "DRAWDOWN_PATTERN",
                "severity": "HIGH" if max_streak >= 5 else "MEDIUM",
                "confidence": confidence,
                "period_key": period,
                "title": f"Observed losing sequence of {max_streak} consecutive closing fills",
                "observation": f"FIFO accounting observed up to {max_streak} back-to-back losing closing fills in this {period} window.",
                "explanation": "Clustered consecutive losses often reflect adverse regime shifts or unhedged directional bias. Attaching bracket stop-losses via Position Guard caps tail risk per position without guaranteeing zero slippage.",
                "metrics": {"max_loss_streak": max_streak, "net_realized_pnl": summary.get("net_realized_pnl", 0.0)},
                "evidence_refs": neg_refs,
            }
        )

    # 4. Liquidation-related events
    liq_count = int(summary.get("liquidation_events", 0))
    if liq_count > 0:
        liq_refs = [f.exchange_fill_id for f in fills if f.is_liquidation][:8]
        insights.append(
            {
                "insight_code": "LIQUIDATION_ACTIVITY_DETECTED",
                "category": "RISK_CONTROL",
                "severity": "CRITICAL",
                "confidence": "HIGH",
                "period_key": period,
                "title": f"{liq_count} liquidation-related execution(s) recorded",
                "observation": f"Detected {liq_count} fill(s) tagged with liquidation type or liquidation fee metadata.",
                "explanation": "Liquidation fills carry elevated penalty fees and forced market execution. Setting an explicit whole-position stop trigger in Position Guard well above liquidation distance reduces liquidation likelihood.",
                "metrics": {"liquidation_events": liq_count},
                "evidence_refs": liq_refs,
            }
        )

    # 5. Recent period deterioration vs earlier period
    periods = summary_payload.get("period_performance", [])
    if len(periods) >= 4:
        mid = len(periods) // 2
        early_net = sum(p["net_pnl"] for p in periods[:mid])
        recent_net = sum(p["net_pnl"] for p in periods[mid:])
        if recent_net < early_net - 25.0 and recent_net < 0:
            recent_refs = [f.exchange_fill_id for f in fills[:8]]
            insights.append(
                {
                    "insight_code": "RECENT_PERFORMANCE_DETERIORATION",
                    "category": "PERFORMANCE_TREND",
                    "severity": "HIGH",
                    "confidence": confidence,
                    "period_key": period,
                    "title": "Recent trading sessions underperformed earlier baseline",
                    "observation": f"Earlier sessions netted ${early_net:,.2f} across {mid} day(s), while recent {len(periods)-mid} day(s) netted ${recent_net:,.2f}.",
                    "explanation": "Performance shifted negatively in recent sessions. Consider tightening stop-loss buffers and confirming current volatility before increasing leverage.",
                    "metrics": {"early_net_pnl": round(early_net, 2), "recent_net_pnl": round(recent_net, 2)},
                    "evidence_refs": recent_refs,
                }
            )

    # 6. Trading frequency spike
    act_days = summary_payload.get("activity_by_day", [])
    if len(act_days) >= 3:
        avg_daily = sum(d["executions"] for d in act_days[:-1]) / max(1, len(act_days) - 1)
        latest_day = act_days[-1]
        if latest_day["executions"] >= max(6, avg_daily * 2.0):
            recent_refs = [f.exchange_fill_id for f in fills[:8]]
            insights.append(
                {
                    "insight_code": "EXECUTION_FREQUENCY_SPIKE",
                    "category": "ACTIVITY",
                    "severity": "MEDIUM",
                    "confidence": confidence,
                    "period_key": period,
                    "title": f"Execution frequency spiked to {latest_day['executions']} fills on {latest_day['date']}",
                    "observation": f"Latest active day ({latest_day['date']}) recorded {latest_day['executions']} fills versus prior daily average of {avg_daily:.1f}.",
                    "explanation": "Elevated turnover increases cumulative commission drag. Review whether rapid re-entries are aligned with planned risk limits.",
                    "metrics": {"latest_day_executions": latest_day["executions"], "prior_avg_daily": round(avg_daily, 2)},
                    "evidence_refs": recent_refs,
                }
            )

    # 7. Unsupported product notice if applicable
    unsupported = int(summary.get("unsupported_fills_count", 0))
    if unsupported > 0:
        u_refs = [f.exchange_fill_id for f in fills if f.accounting_status == "UNSUPPORTED"][:8]
        insights.append(
            {
                "insight_code": "UNSUPPORTED_CONTRACT_ACCOUNTING",
                "category": "ACCOUNTING_TRANSPARENCY",
                "severity": "INFO",
                "confidence": "HIGH",
                "period_key": period,
                "title": f"{unsupported} fill(s) excluded from authoritative P&L",
                "observation": f"{unsupported} fill(s) belong to unsupported settlement/quanto contract types and are shown as UNSUPPORTED.",
                "explanation": "VIGIL only publishes FIFO realised P&L where the product metadata and settlement math are verified.",
                "metrics": {"unsupported_fills_count": unsupported},
                "evidence_refs": u_refs,
            }
        )

    # Persist latest insight snapshot cleanly when a connection_id is attached
    if connection_id:
        db.query(TradeInsight).filter(
            TradeInsight.user_id == user_id,
            TradeInsight.connection_id == connection_id,
            TradeInsight.period_key == period,
        ).delete()
        for ins in insights:
            db.add(
                TradeInsight(
                    user_id=user_id,
                    connection_id=connection_id,
                    insight_code=ins["insight_code"],
                    category=ins["category"],
                    severity=ins["severity"],
                    confidence=ins["confidence"],
                    period_key=period,
                    title=ins["title"],
                    observation=ins["observation"],
                    explanation=ins["explanation"],
                    metrics_json=ins["metrics"],
                    evidence_refs_json={"exchange_fill_ids": ins["evidence_refs"]},
                )
            )
        db.commit()

    return insights
