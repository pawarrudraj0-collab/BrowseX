"""Independent validation layer for research plans."""

import re

from app.planner.exceptions import PlannerValidationError
from app.planner.schemas import GeminiPlanDraft, ResearchPlan

_DANGEROUS_PATTERNS = [
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"\b(eval|exec)\s*\(", re.IGNORECASE),
    re.compile(r"\b(subprocess|os\.system|__import__)\b", re.IGNORECASE),
    re.compile(r"\bdocument\.(cookie|location)\b", re.IGNORECASE),
    re.compile(r"\b(rm\s+-rf|del\s+/f|format\s+[a-z]:)", re.IGNORECASE),
    re.compile(r"file://", re.IGNORECASE),
    re.compile(r"\b(page\.evaluate|playwright\.)", re.IGNORECASE),
]


def _check_forbidden_content(text: str, field_name: str) -> None:
    """Check text for forbidden executable code, scripts, or dangerous directives."""
    for pattern in _DANGEROUS_PATTERNS:
        if pattern.search(text):
            raise PlannerValidationError(
                f"Field '{field_name}' contains forbidden executable code or script pattern: '{pattern.pattern}'."
            )


def validate_plan_draft(
    draft: GeminiPlanDraft,
    original_objective: str,
    max_sources: int = 10,
    max_steps: int = 20,
) -> ResearchPlan:
    """Validate a GeminiPlanDraft against all domain, security, and integrity rules.

    Returns a validated ResearchPlan or raises PlannerValidationError.
    """
    clean_objective = original_objective.strip()
    if len(clean_objective) < 3:
        raise PlannerValidationError("Original objective must not be empty.")

    # 1. Completeness checks
    if not draft.objective_summary.strip():
        raise PlannerValidationError("Objective summary must not be empty.")
    if not draft.topic.strip():
        raise PlannerValidationError("Topic must not be empty.")
    if not draft.intent.strip():
        raise PlannerValidationError("Intent must not be empty.")

    # 2. Source limits
    if not draft.sources:
        raise PlannerValidationError("Plan must define at least one source.")
    if len(draft.sources) > max_sources:
        raise PlannerValidationError(
            f"Plan exceeds maximum allowed sources ({len(draft.sources)} > {max_sources})."
        )

    # 3. Step limits
    if not draft.steps:
        raise PlannerValidationError("Plan must define at least one research step.")
    if len(draft.steps) > max_steps:
        raise PlannerValidationError(
            f"Plan exceeds maximum allowed steps ({len(draft.steps)} > {max_steps})."
        )

    # 4. Criteria checks
    if not draft.criteria:
        raise PlannerValidationError("Plan must define at least one comparison criterion.")
    for idx, crit in enumerate(draft.criteria):
        if not crit.name.strip():
            raise PlannerValidationError(f"Criterion at index {idx} has an empty name.")
        if not crit.description.strip():
            raise PlannerValidationError(f"Criterion '{crit.name}' has an empty description.")
        _check_forbidden_content(crit.name, f"criteria[{idx}].name")
        _check_forbidden_content(crit.description, f"criteria[{idx}].description")

    # 5. Unique source IDs
    source_ids: set[str] = set()
    for idx, source in enumerate(draft.sources):
        clean_id = source.source_id.strip()
        if not clean_id:
            raise PlannerValidationError(f"Source at index {idx} has an empty source_id.")
        if clean_id in source_ids:
            raise PlannerValidationError(f"Duplicate source_id detected: '{clean_id}'.")
        source_ids.add(clean_id)

        if not source.purpose.strip():
            raise PlannerValidationError(f"Source '{clean_id}' has an empty purpose.")
        if not source.suggested_search_query.strip():
            raise PlannerValidationError(f"Source '{clean_id}' has an empty search query.")

        _check_forbidden_content(source.purpose, f"sources[{idx}].purpose")
        _check_forbidden_content(
            source.suggested_search_query, f"sources[{idx}].suggested_search_query"
        )

    # 6. Unique step IDs and source references
    step_ids: set[str] = set()
    for idx, step in enumerate(draft.steps):
        clean_id = step.step_id.strip()
        if not clean_id:
            raise PlannerValidationError(f"Step at index {idx} has an empty step_id.")
        if clean_id in step_ids:
            raise PlannerValidationError(f"Duplicate step_id detected: '{clean_id}'.")
        step_ids.add(clean_id)

        ref_source = step.source_id.strip()
        if ref_source not in source_ids:
            raise PlannerValidationError(
                f"Step '{clean_id}' references unknown source_id '{ref_source}'."
            )

        if not step.description.strip():
            raise PlannerValidationError(f"Step '{clean_id}' has an empty description.")
        if not step.expected_information.strip():
            raise PlannerValidationError(f"Step '{clean_id}' has empty expected_information.")
        if not step.success_condition.strip():
            raise PlannerValidationError(f"Step '{clean_id}' has an empty success_condition.")

        _check_forbidden_content(step.description, f"steps[{idx}].description")
        _check_forbidden_content(
            step.expected_information, f"steps[{idx}].expected_information"
        )
        _check_forbidden_content(
            step.success_condition, f"steps[{idx}].success_condition"
        )

    # 7. Verification requirements
    if not draft.verification_requirements:
        raise PlannerValidationError("Plan must define at least one verification requirement.")
    for idx, v in enumerate(draft.verification_requirements):
        if not v.requirement.strip():
            raise PlannerValidationError(
                f"Verification requirement at index {idx} has an empty requirement text."
            )
        if not v.validation_method.strip():
            raise PlannerValidationError(
                f"Verification requirement at index {idx} has an empty validation method."
            )
        _check_forbidden_content(v.requirement, f"verification_requirements[{idx}].requirement")
        _check_forbidden_content(
            v.validation_method, f"verification_requirements[{idx}].validation_method"
        )

    # 8. Completion conditions
    if not draft.completion_conditions:
        raise PlannerValidationError("Plan must define at least one completion condition.")
    clean_conditions: list[str] = []
    for idx, cond in enumerate(draft.completion_conditions):
        clean_cond = cond.strip()
        if len(clean_cond) < 5:
            raise PlannerValidationError(
                f"Completion condition at index {idx} is too short or empty: '{cond}'."
            )
        _check_forbidden_content(clean_cond, f"completion_conditions[{idx}]")
        clean_conditions.append(clean_cond)

    # 9. Top-level forbidden content checks
    _check_forbidden_content(draft.objective_summary, "objective_summary")
    _check_forbidden_content(draft.topic, "topic")
    _check_forbidden_content(draft.intent, "intent")

    return ResearchPlan(
        original_objective=clean_objective,
        objective_summary=draft.objective_summary.strip(),
        topic=draft.topic.strip(),
        intent=draft.intent.strip(),
        target_source_count=draft.target_source_count,
        criteria=draft.criteria,
        sources=draft.sources,
        steps=draft.steps,
        verification_requirements=draft.verification_requirements,
        completion_conditions=clean_conditions,
    )
