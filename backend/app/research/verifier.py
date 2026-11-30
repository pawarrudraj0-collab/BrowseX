"""Deterministic verification engine and cross-source contradiction detector."""

from datetime import datetime, timezone
import logging
import re
from typing import Any

from app.research.schemas import (
    ContradictionRecord,
    EvidenceSnippet,
    ResearchFinding,
    SourceRecord,
    VerificationResult,
)

logger = logging.getLogger(__name__)


def _normalize_value_for_comparison(val: str) -> str:
    """Normalize numeric/text value for semantic contradiction detection."""
    cleaned = re.sub(r"[\s\-_,.]+", " ", val).strip().lower()
    return cleaned


class ResearchVerifier:
    """Performs deterministic verification of extracted claims and detects cross-source contradictions."""

    def verify_finding(
        self,
        finding: ResearchFinding,
        snippet: EvidenceSnippet,
        source: SourceRecord,
        observation_text: str | None = None,
    ) -> VerificationResult:
        """Deterministically audit a finding against its evidence snippet and source record."""
        checks: dict[str, bool] = {}
        reasons: list[str] = []

        # 1. Exact quote verification
        quote = snippet.verbatim_quote
        if not quote or not quote.strip():
            checks["exact_quote_match"] = False
            reasons.append("Evidence snippet verbatim quote is empty.")
        elif finding.verbatim_quote != quote:
            checks["exact_quote_match"] = False
            reasons.append(
                f"Finding quote does not match evidence snippet quote exactly: '{finding.verbatim_quote}' != '{quote}'."
            )
        elif observation_text is not None and quote not in observation_text:
            checks["exact_quote_match"] = False
            reasons.append("Evidence quote was not found as an exact substring in the page observation text.")
        else:
            checks["exact_quote_match"] = True

        # 2. Strict task isolation
        if not (finding.task_id == snippet.task_id == source.task_id):
            checks["task_isolated"] = False
            reasons.append(
                f"Task ID mismatch: finding={finding.task_id}, snippet={snippet.task_id}, source={source.task_id}."
            )
        else:
            checks["task_isolated"] = True

        # 3. Source accessibility and validity
        if not source.canonical_url.startswith(("http://", "https://")):
            checks["source_accessible"] = False
            reasons.append(f"Invalid source canonical URL protocol: '{source.canonical_url}'.")
        elif source.http_status is not None and (source.http_status >= 400 or source.http_status < 200):
            checks["source_accessible"] = False
            reasons.append(f"Source returned HTTP error status: {source.http_status}.")
        else:
            checks["source_accessible"] = True

        # 4. Contextual & Semantic Evidence Validation
        semantic_ok = True
        quote_lower = quote.lower()
        val_lower = finding.value.lower()
        field = finding.field_name.lower().strip()

        # Case A: Free trial vs Free product
        if field == "price" and ("free" in val_lower or val_lower in ("$0", "0", "₹0")):
            if re.search(r"\b(?:trial|free\s+trial|days?\s+free|free\s+for\s+\d+\s+days?)\b", quote_lower):
                if not re.search(r"\b(?:free\s+to\s+audit|free\s+course|always\s+free|100%\s+free)\b", quote_lower):
                    semantic_ok = False
                    reasons.append("Evidence indicates a temporary free trial rather than a free product.")

        # Case B: Historic / Previous course reference
        if field in ("duration", "price"):
            if re.search(r"\b(?:previous(?:ly)?|former(?:ly)?|last\s+year|prior\s+cohort|past\s+course|retired)\b", quote_lower):
                semantic_ok = False
                reasons.append("Evidence refers to a historic or previous course rather than the current course.")

        # Case D: Discount / Savings mistaken for product price
        if field == "price":
            discount_match = re.search(
                r"\b(?:save|saving|discount|off|cashback|reduced\s+by)\s*([₹$€£]?\s*[\d,]+(?:\.\d{2})?)",
                quote_lower,
            )
            if discount_match:
                discount_raw = discount_match.group(1).replace(" ", "")
                clean_val = val_lower.replace(" ", "")
                if discount_raw in clean_val or clean_val in discount_raw:
                    if not re.search(r"\b(?:price|cost|fee|pay|now|only)\s*[:=]?\s*[₹$€£]?\s*[\d,]+", quote_lower):
                        semantic_ok = False
                        reasons.append(f"Evidence specifies a savings or discount amount ('{discount_match.group(0)}') rather than actual price.")

        # Case E: Unsupported items in multi-item claims (e.g. curriculum)
        if field == "curriculum":
            claimed_items = [
                item.strip()
                for item in re.split(r"[,;/]|\band\b", val_lower)
                if len(item.strip()) > 1
            ]
            unsupported_items = []
            for item in claimed_items:
                if not re.search(r"\b" + re.escape(item) + r"\b", quote_lower):
                    unsupported_items.append(item)
            if unsupported_items:
                semantic_ok = False
                reasons.append(
                    f"Claim asserts items not supported by evidence quote: {', '.join(repr(i) for i in unsupported_items)}."
                )

        # Case C: Beginner suitability validation
        if field == "beginner_suitability":
            if "beginner" in val_lower:
                if re.search(r"\b(?:advanced|prior\s+experience\s+required|\d+\+?\s*years?\s+experience)\b", quote_lower) and not re.search(r"\bno\s+prior\s+experience\b", quote_lower):
                    semantic_ok = False
                    reasons.append("Evidence contradicts beginner suitability (requires advanced/prior experience).")

        checks["semantic_validity"] = semantic_ok

        # Determine overall result
        passed = all(checks.values())
        if passed:
            finding.verification_status = "verified"
        else:
            finding.verification_status = "rejected"
            finding.notes = "; ".join(reasons)

        return VerificationResult(
            task_id=finding.task_id,
            finding_id=finding.finding_id,
            passed=passed,
            checks=checks,
            reasons=reasons,
            verified_at=datetime.now(timezone.utc),
        )

    def detect_contradictions(
        self,
        findings: list[ResearchFinding],
    ) -> list[ContradictionRecord]:
        """Detect conflicting values across sources for the same entity and field.

        Preserves ALL contradictory findings without selecting an arbitrary winner.
        """
        contradictions: list[ContradictionRecord] = []

        # Group by (entity_name, field_name)
        grouped: dict[tuple[str, str], list[ResearchFinding]] = {}
        for f in findings:
            if f.verification_status == "rejected":
                continue
            key = (f.entity_name.lower().strip(), f.field_name.lower().strip())
            grouped.setdefault(key, []).append(f)

        now = datetime.now(timezone.utc)

        for (entity_norm, field_norm), group in grouped.items():
            if len(group) < 2:
                continue

            # Check for conflicting normalized values
            normalized_values = {f.finding_id: _normalize_value_for_comparison(f.value) for f in group}
            unique_norm_vals = set(normalized_values.values())

            if len(unique_norm_vals) > 1:
                # Contradiction detected
                conflicting_vals = list({f.value for f in group})
                finding_ids = [f.finding_id for f in group]
                source_ids = list({f.source_id for f in group})

                desc = (
                    f"Conflicting values reported for '{field_norm}' of '{group[0].entity_name}' "
                    f"across {len(source_ids)} source(s): {', '.join(repr(v) for v in conflicting_vals)}."
                )

                for f in group:
                    f.verification_status = "contradictory"
                    f.notes = f"Contradiction detected: {desc}"

                contradictions.append(
                    ContradictionRecord(
                        task_id=group[0].task_id,
                        entity_name=group[0].entity_name,
                        field_name=field_norm,
                        finding_ids=finding_ids,
                        conflicting_values=conflicting_vals,
                        description=desc,
                        detected_at=now,
                    )
                )

        return contradictions

    def verify_task_findings(
        self,
        task_id: str,
        findings: list[ResearchFinding],
        snippets: dict[str, EvidenceSnippet],
        sources: dict[str, SourceRecord],
        observation_texts: dict[str, str] | None = None,
    ) -> tuple[list[VerificationResult], list[ContradictionRecord]]:
        """Run full deterministic verification and contradiction detection on all task findings."""
        results: list[VerificationResult] = []
        obs_texts = observation_texts or {}

        for finding in findings:
            snip = snippets.get(finding.evidence_snippet_id)
            src = sources.get(finding.source_id)

            if snip is None or src is None:
                vr = VerificationResult(
                    task_id=task_id,
                    finding_id=finding.finding_id,
                    passed=False,
                    checks={"evidence_present": False},
                    reasons=[f"Missing snippet or source record for finding {finding.finding_id}"],
                    verified_at=datetime.now(timezone.utc),
                )
                finding.verification_status = "rejected"
                results.append(vr)
                continue

            obs_text = obs_texts.get(src.source_id)
            vr = self.verify_finding(finding, snip, src, observation_text=obs_text)
            results.append(vr)

        # Detect contradictions among valid findings
        contradictions = self.detect_contradictions(findings)
        return results, contradictions
