from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Structured response schema for the health check endpoint."""

    status: Literal["ok"] = Field(description="Operational status of the API service.")
    service: str = Field(description="Name of the backend service.")
    version: str = Field(description="Current backend API version.")
    environment: str = Field(description="Active runtime environment.")
    planner_model: str = Field(default="gemini · gemini-2.5-flash", description="Active LLM provider and model.")
    timestamp: datetime = Field(description="UTC timestamp when the check was evaluated.")
