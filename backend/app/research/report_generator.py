"""Comparison report synthesis engine compiling verified research findings into a structured matrix."""

from datetime import datetime, timezone
import logging

from app.research.schemas import (
    ComparisonMatrixEntry,
    ContradictionRecord,
    MissingData,
    ReportCompletionStatus,
    ResearchFinding,
    ResearchReport,
    SourceRecord,
)

logger = logging.getLogger(__name__)


class ResearchReportGenerator:
    """Generates structured comparison reports with side-by-side matrices and explicit missing data."""

    def generate_report(
        self,
        task_id: str,
        objective: str,
        topic: str,
        sources: list[SourceRecord],
        findings: list[ResearchFinding],
        missing_data: list[MissingData],
        contradictions: list[ContradictionRecord],
        required_fields: list[str] | None = None,
    ) -> ResearchReport:
        """Synthesize all research artifacts into a comprehensive ResearchReport."""
        if required_fields:
            fields = [f.strip().lower() for f in required_fields if f.strip()]
        else:
            fields = sorted(
                {f.field_name.strip().lower() for f in findings if f.field_name.strip()}
                | {m.field_name.strip().lower() for m in missing_data if m.field_name.strip()}
            )

        # Map source_id -> canonical_url
        source_map = {s.source_id: s.canonical_url for s in sources}

        # Group findings and missing data by entity
        entity_findings: dict[str, list[ResearchFinding]] = {}
        for f in findings:
            entity_findings.setdefault(f.entity_name, []).append(f)

        entity_missing: dict[str, list[str]] = {}
        for m in missing_data:
            entity_missing.setdefault(m.entity_name, []).append(m.field_name)

        all_entities = list(
            set(list(entity_findings.keys()) + list(entity_missing.keys()))
        )
        all_entities.sort()

        comparison_matrix: list[ComparisonMatrixEntry] = []

        for entity in all_entities:
            entity_f_list = entity_findings.get(entity, [])
            fields_dict: dict[str, str | None] = {}
            evidence_quotes: dict[str, str] = {}
            entity_sources: set[str] = set()

            for f in entity_f_list:
                # Include verified or contradictory findings
                if f.verification_status in ("verified", "contradictory"):
                    fields_dict[f.field_name] = f.value
                    evidence_quotes[f.field_name] = f.verbatim_quote
                    if f.source_id in source_map:
                        entity_sources.add(source_map[f.source_id])

            # Determine missing fields for this entity
            missing_set = set(entity_missing.get(entity, []))
            for f_name in fields:
                if f_name not in fields_dict:
                    fields_dict[f_name] = None
                    missing_set.add(f_name)

            comparison_matrix.append(
                ComparisonMatrixEntry(
                    entity_name=entity,
                    fields=fields_dict,
                    evidence_quotes=evidence_quotes,
                    sources=sorted(list(entity_sources)),
                    missing_fields=sorted(list(missing_set)),
                )
            )

        # Determine completion status
        verified_count = sum(
            1 for f in findings if f.verification_status in ("verified", "contradictory")
        )
        if not sources or verified_count == 0:
            completion_status: ReportCompletionStatus = "inconclusive"
        elif missing_data or any(len(e.missing_fields) > 0 for e in comparison_matrix):
            completion_status = "partial"
        else:
            completion_status = "complete"

        # Construct executive summary
        summary_lines = [
            f"# Research Report: {topic}",
            f"**Objective:** {objective}",
            f"**Status:** {completion_status.upper()}",
            f"**Sources Analyzed:** {len(sources)} canonical source(s)",
            f"**Entities Evaluated:** {len(all_entities)}",
            "",
            "## Key Findings Matrix:",
        ]

        if not comparison_matrix:
            summary_lines.append("No structured findings could be extracted or verified from visited sources.")
        else:
            for entry in comparison_matrix:
                summary_lines.append(f"### {entry.entity_name}")
                for k, v in entry.fields.items():
                    val_str = v if v is not None else "_[Not Stated / Missing]_"
                    quote_str = f" (Evidence: \"{entry.evidence_quotes[k]}\")" if k in entry.evidence_quotes else ""
                    summary_lines.append(f"- **{k.capitalize()}:** {val_str}{quote_str}")
                if entry.missing_fields:
                    summary_lines.append(f"- **Missing Information:** {', '.join(entry.missing_fields)}")
                summary_lines.append("")

        if contradictions:
            summary_lines.append("## Identified Contradictions:")
            for c in contradictions:
                summary_lines.append(f"- **{c.entity_name} ({c.field_name}):** {c.description}")
            summary_lines.append("")

        if missing_data:
            summary_lines.append("## Explicit Missing Data Disclosures:")
            for m in missing_data:
                src_note = f" on source {m.source_id}" if m.source_id else ""
                summary_lines.append(f"- **{m.entity_name} - {m.field_name}:** {m.reason}{src_note}")

        return ResearchReport(
            task_id=task_id,
            objective=objective,
            topic=topic,
            entities_compared=all_entities,
            comparison_matrix=comparison_matrix,
            sources=sources,
            findings=findings,
            missing_data=missing_data,
            contradictions=contradictions,
            completion_status=completion_status,
            executive_summary="\n".join(summary_lines),
            generated_at=datetime.now(timezone.utc),
        )
