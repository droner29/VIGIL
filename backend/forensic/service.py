from sqlalchemy.orm import Session

from backend.database.models import ForensicReport
from backend.database.repositories import GovernanceRepository
from backend.forensic.llm_adapter import generate_forensic_explanation
from backend.forensic.retriever import retrieve_incident_evidence
from backend.monitoring.events import event_bus


class ForensicAutopsyService:
    """Generates and persists read-only RAG incident autopsy reports."""

    def __init__(self, db: Session):
        self.db = db
        self.gov = GovernanceRepository(db)

    def is_ai_enabled(self) -> bool:
        pref = self.gov.get_setting("platform_preferences")
        if pref and isinstance(pref.value_json, dict) and "ai_explanations_enabled" in pref.value_json:
            return bool(pref.value_json["ai_explanations_enabled"])
        return True

    def get_or_generate_autopsy(
        self,
        incident_id: str,
        user_id: str | None = None,
        regenerate: bool = False,
        ai_enabled_override: bool | None = None,
    ) -> ForensicReport:
        if not regenerate:
            existing = self.gov.get_forensic_report(incident_id)
            if existing:
                return existing

        ai_enabled = self.is_ai_enabled() if ai_enabled_override is None else ai_enabled_override
        evidence = retrieve_incident_evidence(self.db, incident_id)
        generated = generate_forensic_explanation(evidence, ai_enabled=ai_enabled)

        report = ForensicReport(
            incident_id=incident_id,
            strategy_id=evidence["strategy"]["id"],
            provider=generated["provider"],
            model_name=generated["model_name"],
            is_fallback=generated["is_fallback"],
            evidence_refs_json={
                "refs": evidence["evidence_refs"],
                "fallback_reason": generated.get("fallback_reason"),
            },
            report_json=generated["report_json"],
            raw_markdown=generated["raw_markdown"],
        )
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)

        self.gov.record_audit(
            event_type="AUTOPSY_GENERATED",
            user_id=user_id,
            strategy_id=report.strategy_id,
            model_version=report.model_name,
            details={
                "incident_id": incident_id,
                "report_id": report.id,
                "provider": report.provider,
                "is_fallback": report.is_fallback,
                "ai_enabled": ai_enabled,
            },
        )
        event_bus.publish_sync(
            "AUTOPSY_GENERATED",
            report.strategy_id,
            {"incident_id": incident_id, "provider": report.provider, "is_fallback": report.is_fallback},
        )
        return report
