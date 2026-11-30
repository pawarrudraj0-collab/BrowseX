"""Pydantic schemas for BrowseX research verification, source tracking, and report synthesis."""

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class SourceRecord(BaseModel):
    """Canonical tracking record for a visited website or documentation source."""

    source_id: str = Field(default_factory=lambda: f"src_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    url: str = Field(description="Raw requested or redirected URL.")
    canonical_url: str = Field(description="Normalized canonical URL stripped of tracking parameters.")
    title: str | None = Field(default=None, description="Page title as observed in DOM.")
    http_status: int | None = Field(default=None, description="HTTP status code if captured.")
    first_visited_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of first visit during this task.",
    )
    last_visited_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of most recent visit during this task.",
    )
    visit_count: int = Field(default=1, ge=1, description="Number of times navigated/observed.")
    redirect_history: list[str] = Field(
        default_factory=list,
        description="Ordered list of intermediate redirect URLs leading to this canonical URL.",
    )
    reliability_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Assessed source reliability score.",
    )


class EvidenceSnippet(BaseModel):
    """An exact verbatim quote extracted directly from an observed web page."""

    snippet_id: str = Field(default_factory=lambda: f"ev_{uuid4().hex[:10]}")
    source_id: str = Field(description="Source record where this snippet was observed.")
    task_id: str = Field(description="Associated research task ID.")
    verbatim_quote: str = Field(
        min_length=1,
        description="Exact substring present in the visible page text. Never hallucinated or paraphrased.",
    )
    context_before: str | None = Field(
        default=None,
        description="Preceding text context for verification readability.",
    )
    context_after: str | None = Field(
        default=None,
        description="Succeeding text context for verification readability.",
    )
    char_offset: int | None = Field(
        default=None,
        description="Character start offset within the visible text if recorded.",
    )
    extracted_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when snippet was extracted.",
    )


VerificationStatus = Literal["unverified", "verified", "rejected", "contradictory"]


class ResearchFinding(BaseModel):
    """A specific factual claim tied directly to an evidence snippet and source."""

    finding_id: str = Field(default_factory=lambda: f"fnd_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    source_id: str = Field(description="Source record ID where this fact was identified.")
    entity_name: str = Field(description="Entity name (e.g., 'Coursera Python for Everybody').")
    field_name: str = Field(description="Attribute or criterion name (e.g., 'price', 'duration').")
    value: str = Field(description="Extracted value or description.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Extraction confidence.")
    evidence_snippet_id: str = Field(description="ID of the supporting EvidenceSnippet.")
    verbatim_quote: str = Field(
        min_length=1,
        description="Verbatim supporting text quote copied from EvidenceSnippet for quick reference.",
    )
    verification_status: VerificationStatus = Field(
        default="unverified",
        description="Deterministic verification status.",
    )
    notes: str | None = Field(default=None, description="Optional verification or context notes.")
    extracted_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when finding was created.",
    )


class MissingData(BaseModel):
    """Explicit record of required research criteria that could not be verified on a source."""

    missing_id: str = Field(default_factory=lambda: f"miss_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    entity_name: str = Field(description="Entity name for which the criterion was sought.")
    field_name: str = Field(description="Name of the missing field/criterion.")
    reason: str = Field(description="Explicit explanation of why data was missing or not verifiable.")
    source_id: str | None = Field(
        default=None,
        description="Source ID inspected where data was absent, if applicable.",
    )
    reported_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when missing data was recorded.",
    )


class ContradictionRecord(BaseModel):
    """Explicit record of conflicting evidence discovered across sources."""

    contradiction_id: str = Field(default_factory=lambda: f"cntr_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    entity_name: str = Field(description="Entity with conflicting values.")
    field_name: str = Field(description="Field where contradiction was detected.")
    finding_ids: list[str] = Field(
        default_factory=list,
        description="IDs of all contradictory ResearchFindings.",
    )
    conflicting_values: list[str] = Field(
        default_factory=list,
        description="The differing values observed across sources.",
    )
    description: str = Field(description="Human-readable summary of the discrepancy.")
    detected_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when contradiction was detected.",
    )


class VerificationResult(BaseModel):
    """Deterministic audit result for a research finding."""

    verification_id: str = Field(default_factory=lambda: f"vrf_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    finding_id: str = Field(description="ID of the research finding evaluated.")
    passed: bool = Field(description="Whether all deterministic verification checks passed.")
    checks: dict[str, bool] = Field(
        default_factory=dict,
        description="Individual checks: exact_quote_match, task_isolated, source_accessible, etc.",
    )
    reasons: list[str] = Field(
        default_factory=list,
        description="List of failure reasons or verification notes.",
    )
    verified_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp of verification run.",
    )


class ComparisonMatrixEntry(BaseModel):
    """Structured row in a multi-entity comparison matrix."""

    entity_name: str = Field(description="Entity being compared (e.g. course name).")
    fields: dict[str, str | None] = Field(
        default_factory=dict,
        description="Mapping of criterion name to verified value.",
    )
    evidence_quotes: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping of criterion name to supporting verbatim quote.",
    )
    sources: list[str] = Field(
        default_factory=list,
        description="URLs or IDs of sources backing this entity's findings.",
    )
    missing_fields: list[str] = Field(
        default_factory=list,
        description="List of criteria that could not be found or verified for this entity.",
    )


ReportCompletionStatus = Literal["complete", "partial", "inconclusive"]


class ResearchReport(BaseModel):
    """Complete synthesized research comparison report backed by verified evidence."""

    report_id: str = Field(default_factory=lambda: f"rep_{uuid4().hex[:10]}")
    task_id: str = Field(description="Associated research task ID.")
    objective: str = Field(description="Original user research objective.")
    topic: str = Field(description="Normalized research topic.")
    entities_compared: list[str] = Field(
        default_factory=list,
        description="List of entities thoroughly analyzed.",
    )
    comparison_matrix: list[ComparisonMatrixEntry] = Field(
        default_factory=list,
        description="Side-by-side comparison matrix of verified criteria.",
    )
    sources: list[SourceRecord] = Field(
        default_factory=list,
        description="All canonical sources visited and cited in this report.",
    )
    findings: list[ResearchFinding] = Field(
        default_factory=list,
        description="All individual verified and unverified findings.",
    )
    missing_data: list[MissingData] = Field(
        default_factory=list,
        description="Explicit record of missing or unstated information.",
    )
    contradictions: list[ContradictionRecord] = Field(
        default_factory=list,
        description="Identified cross-source contradictions.",
    )
    completion_status: ReportCompletionStatus = Field(
        default="complete",
        description="Assessment of research completeness against plan criteria.",
    )
    executive_summary: str = Field(
        description="Executive summary synthesizing findings with citations.",
    )
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when report was synthesized.",
    )


# --- Extraction Drafting Schemas (used during LLM extraction) ---


class ExtractedFindingDraft(BaseModel):
    """Draft finding extracted from page text, requiring deterministic verification."""

    entity_name: str = Field(description="Entity name observed on the page.")
    field_name: str = Field(description="Criterion name (e.g. 'price', 'duration').")
    value: str = Field(description="Extracted value or summary.")
    verbatim_quote: str = Field(
        description="EXACT substring from the visible text backing this claim."
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ExtractionDraft(BaseModel):
    """Structured extraction container for Gemini or fallback extractor."""

    findings: list[ExtractedFindingDraft] = Field(
        default_factory=list,
        description="List of extracted candidate findings.",
    )
    unmentioned_fields: list[str] = Field(
        default_factory=list,
        description="List of requested criteria definitely not present in the visible text.",
    )


# --- API Response Wrappers ---


class SourcesResponse(BaseModel):
    """API response listing sources for a task."""

    task_id: str
    total: int
    sources: list[SourceRecord]


class FindingsResponse(BaseModel):
    """API response listing extracted research findings for a task."""

    task_id: str
    total: int
    findings: list[ResearchFinding]


class VerificationSummaryResponse(BaseModel):
    """API response detailing verification results and contradictions for a task."""

    task_id: str
    total_verifications: int
    verified_count: int
    rejected_count: int
    contradiction_count: int
    verifications: list[VerificationResult]
    contradictions: list[ContradictionRecord]


class ResearchReportResponse(BaseModel):
    """API response returning the synthesized research report."""

    task_id: str
    report: ResearchReport | None
