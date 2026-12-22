"""Gemini Intelligence & Planning service."""

import asyncio
import logging
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app.core.config import settings
from app.core.groq_client import call_groq_json, is_gemini_fallback_trigger
from app.core.telemetry import record_gemini_response_usage
from app.planner.exceptions import (
    PlannerAuthenticationError,
    PlannerConfigurationError,
    PlannerError,
    PlannerGenerationError,
    PlannerModelUnavailableError,
    PlannerRateLimitError,
    PlannerTimeoutError,
    PlannerValidationError,
)
from app.planner.prompts import SYSTEM_INSTRUCTION, build_user_prompt
from app.planner.schemas import (
    GeminiPlanDraft,
    PlanGenerationRequest,
    PlannerMetadata,
    PlannerStatusResponse,
    ResearchPlan,
)
from app.planner.validator import validate_plan_draft

logger = logging.getLogger(__name__)


class GeminiPlannerService:
    """Orchestrates natural language research planning via Gemini API."""

    def __init__(self, client: Any | None = None) -> None:
        self._client = client
        self._initialized = client is not None

    def _get_client(self) -> genai.Client:
        """Return the initialized Google Gen AI client or raise PlannerConfigurationError."""
        if self._client is not None:
            return self._client

        if not settings.is_gemini_configured:
            raise PlannerConfigurationError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in the backend environment."
            )

        try:
            import httpx2

            timeout_cfg = httpx2.Timeout(
                connect=30.0,
                read=settings.gemini_timeout_seconds,
                write=30.0,
                pool=30.0,
            )
            self._client = genai.Client(
                api_key=settings.gemini_api_key,
                http_options=types.HttpOptions(
                    api_version="v1beta",
                    async_client_args={"timeout": timeout_cfg},
                ),
            )
            return self._client
        except Exception as exc:
            raise PlannerConfigurationError(
                f"Failed to initialize Gemini client: {exc}"
            ) from exc

    @property
    def is_configured(self) -> bool:
        """Return True if the service has an active or configured client."""
        if self._client is not None:
            return True
        return settings.is_provider_configured(settings.active_provider)

    def get_status(self) -> PlannerStatusResponse:
        """Return safe, non-sensitive readiness status of the planner."""
        if self._client is not None:
            return PlannerStatusResponse(
                configured=True,
                model=settings.gemini_model,
                ready=True,
                provider="gemini",
                message="Planner is configured and ready to generate research plans.",
            )
        provider = settings.active_provider
        configured = settings.is_provider_configured(provider)
        label = settings.active_planner_label
        if configured:
            return PlannerStatusResponse(
                configured=True,
                model=label,
                ready=True,
                provider=provider,
                message=f"Planner is configured ({label}) and ready to generate research plans.",
            )
        return PlannerStatusResponse(
            configured=False,
            model=label,
            ready=False,
            provider=provider,
            message=f"{provider.capitalize()} API key is not configured. Set it in backend/.env.",
        )

    async def generate_plan(
        self, request: PlanGenerationRequest
    ) -> tuple[ResearchPlan, PlannerMetadata]:
        """Convert a user research objective into a validated ResearchPlan."""
        if len(request.objective) > settings.planner_max_objective_length:
            raise PlannerValidationError(
                f"Objective exceeds maximum allowed length ({len(request.objective)} > {settings.planner_max_objective_length})."
            )

        prompt = build_user_prompt(
            objective=request.objective,
            preferred_source_count=request.preferred_source_count,
            comparison_criteria=request.comparison_criteria,
        )

        # Primary Groq execution when Groq is selected as the active provider
        if self._client is None and settings.active_provider == "groq":
            if not settings.is_groq_configured:
                raise PlannerConfigurationError(
                    "Groq API key is not configured. Set GROQ_API_KEY in the backend environment."
                )
            try:
                draft, groq_model = await call_groq_json(
                    system_instruction=SYSTEM_INSTRUCTION,
                    user_prompt=prompt,
                    schema_cls=GeminiPlanDraft,
                    temperature=0.2,
                )
                plan = validate_plan_draft(
                    draft=draft,
                    original_objective=request.objective,
                    max_sources=settings.planner_max_sources,
                    max_steps=settings.planner_max_steps,
                )
                return plan, PlannerMetadata(
                    model=f"groq:{groq_model}",
                    retries_used=0,
                )
            except Exception as exc:
                raise PlannerGenerationError(f"Groq plan generation failed: {exc}") from exc

        client = self._get_client()
        gemini_model = settings.active_model if settings.active_provider == "gemini" else settings.gemini_model

        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=GeminiPlanDraft,
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
        )

        max_retries = max(0, settings.gemini_max_retries)
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(
                        model=gemini_model,
                        contents=prompt,
                        config=config,
                    ),
                    timeout=settings.gemini_timeout_seconds,
                )
                record_gemini_response_usage(response, gemini_model)

                raw_text = getattr(response, "text", None)
                if not raw_text or not raw_text.strip():
                    raise PlannerGenerationError("Gemini returned an empty response.")

                try:
                    draft = GeminiPlanDraft.model_validate_json(raw_text)
                except (ValidationError, ValueError) as json_err:
                    raise PlannerValidationError(
                        f"Gemini response did not conform to the plan schema: {json_err}"
                    ) from json_err

                plan = validate_plan_draft(
                    draft=draft,
                    original_objective=request.objective,
                    max_sources=settings.planner_max_sources,
                    max_steps=settings.planner_max_steps,
                )

                metadata = PlannerMetadata(
                    model=gemini_model,
                    retries_used=attempt,
                )
                return plan, metadata

            except asyncio.TimeoutError as timeout_err:
                last_error = PlannerTimeoutError(
                    f"Gemini API request timed out after {settings.gemini_timeout_seconds} seconds."
                )
                logger.warning(
                    "Gemini API timeout on attempt %d/%d: %s",
                    attempt + 1,
                    max_retries + 1,
                    timeout_err,
                )
            except errors.APIError as api_err:
                code = getattr(api_err, "code", 500)
                msg = getattr(api_err, "message", str(api_err))
                if code in (401, 403):
                    raise PlannerAuthenticationError(
                        f"Gemini API authentication failed: {msg}"
                    ) from api_err
                if code == 404:
                    raise PlannerModelUnavailableError(
                        f"Gemini model '{settings.gemini_model}' is unavailable: {msg}"
                    ) from api_err
                if code == 429:
                    last_error = PlannerRateLimitError(
                        f"Gemini API rate limit or quota exceeded: {msg}"
                    )
                    if settings.is_groq_configured:
                        logger.warning("Gemini 429 quota/rate limit hit; switching immediately to Groq fallback.")
                        break
                elif code in (500, 502, 503, 504):
                    last_error = PlannerModelUnavailableError(
                        f"Gemini service temporarily unavailable ({code}): {msg}"
                    )
                else:
                    raise PlannerGenerationError(
                        f"Gemini API error ({code}): {msg}"
                    ) from api_err

                logger.warning(
                    "Gemini API error (%d) on attempt %d/%d: %s",
                    code,
                    attempt + 1,
                    max_retries + 1,
                    msg,
                )
            except (PlannerValidationError, PlannerGenerationError) as parse_err:
                last_error = parse_err
                logger.warning(
                    "Plan parsing/validation error on attempt %d/%d: %s",
                    attempt + 1,
                    max_retries + 1,
                    parse_err,
                )
            except PlannerError:
                raise
            except Exception as unk_err:
                last_error = PlannerGenerationError(
                    f"Unexpected error during plan generation: {unk_err}"
                )
                logger.warning(
                    "Unexpected error on attempt %d/%d: %s",
                    attempt + 1,
                    max_retries + 1,
                    unk_err,
                )

            if attempt < max_retries:
                backoff = min(0.3 * (2**attempt), 2.0)
                await asyncio.sleep(backoff)

        if settings.is_groq_configured and is_gemini_fallback_trigger(last_error):
            logger.warning("Gemini planner unavailable (%s); falling back to Groq.", last_error)
            try:
                draft, groq_model = await call_groq_json(
                    system_instruction=SYSTEM_INSTRUCTION,
                    user_prompt=prompt,
                    schema_cls=GeminiPlanDraft,
                    temperature=0.2,
                )
                plan = validate_plan_draft(
                    draft=draft,
                    original_objective=request.objective,
                    max_sources=settings.planner_max_sources,
                    max_steps=settings.planner_max_steps,
                )
                return plan, PlannerMetadata(
                    model=f"groq:{groq_model}",
                    retries_used=max_retries + 1,
                )
            except Exception as groq_err:
                logger.warning("Groq planner fallback failed: %s", groq_err)

        if isinstance(last_error, PlannerError):
            raise last_error
        raise PlannerGenerationError(
            f"Failed to generate research plan after {max_retries + 1} attempts."
        ) from last_error
