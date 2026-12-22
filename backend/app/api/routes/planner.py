from typing import NoReturn

from fastapi import APIRouter, HTTPException, Request, status

from app.core.config import SELECTABLE_MODELS, settings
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
from app.planner.schemas import (
    PlanGenerationRequest,
    PlanResponse,
    PlannerModelsResponse,
    PlannerStatusResponse,
    SelectableModelOption,
    SetPlannerModelRequest,
    SetPlannerModelResponse,
)
from app.planner.service import GeminiPlannerService

router = APIRouter(prefix="/planner", tags=["planner"])


def _get_planner_service(request: Request) -> GeminiPlannerService:
    service: GeminiPlannerService | None = getattr(request.app.state, "planner_service", None)
    if service is None:
        service = GeminiPlannerService()
        request.app.state.planner_service = service
    return service


def _raise_http_error(exc: PlannerError) -> NoReturn:
    if isinstance(exc, PlannerConfigurationError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerAuthenticationError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerRateLimitError):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerModelUnavailableError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerTimeoutError):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerValidationError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, PlannerGenerationError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=str(exc),
    ) from exc


@router.get(
    "/status",
    response_model=PlannerStatusResponse,
    summary="Get active planner readiness status",
)
async def get_planner_status(request: Request) -> PlannerStatusResponse:
    """Return whether the planner is configured and ready without leaking secrets."""
    service = _get_planner_service(request)
    return service.get_status()


@router.get(
    "/models",
    response_model=PlannerModelsResponse,
    summary="List selectable LLM provider/model options and active model",
)
async def get_planner_models() -> PlannerModelsResponse:
    """Return currently active provider/model and all selectable options."""
    options = [
        SelectableModelOption(
            provider=opt["provider"],  # type: ignore[arg-type]
            model=opt["model"],
            available=settings.is_provider_configured(opt["provider"]),  # type: ignore[arg-type]
        )
        for opt in SELECTABLE_MODELS
    ]
    return PlannerModelsResponse(
        provider=settings.active_provider,
        model=settings.active_model,
        label=settings.active_planner_label,
        models=options,
    )


@router.post(
    "/model",
    response_model=SetPlannerModelResponse,
    summary="Switch active runtime LLM provider and model",
)
async def set_planner_model(payload: SetPlannerModelRequest) -> SetPlannerModelResponse:
    """Validate and update active runtime provider and model without restarting FastAPI."""
    allowed = {(opt["provider"], opt["model"]) for opt in SELECTABLE_MODELS}
    if (payload.provider, payload.model) not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported provider/model pair: {payload.provider}/{payload.model}",
        )
    settings.set_active_model(payload.provider, payload.model)
    return SetPlannerModelResponse(
        provider=settings.active_provider,
        model=settings.active_model,
        label=settings.active_planner_label,
        available=settings.is_provider_configured(settings.active_provider),
    )


@router.post(
    "/plan",
    response_model=PlanResponse,
    status_code=status.HTTP_200_OK,
    summary="Generate a validated research plan using Gemini",
)
async def create_research_plan(
    payload: PlanGenerationRequest,
    request: Request,
) -> PlanResponse:
    """Analyze a natural-language research objective and return a structured plan."""
    service = _get_planner_service(request)
    try:
        plan, metadata = await service.generate_plan(payload)
        return PlanResponse(
            plan=plan,
            model=metadata.model,
            metadata=metadata,
        )
    except PlannerError as exc:
        _raise_http_error(exc)
