"""Pydantic response models for OpenAPI documentation (/docs).

All forecast and raw-data models use ``extra="allow"`` and optional defaults
so older stored ``data.json`` snapshots and newly added EPİAŞ fields pass
through unchanged without dropping or injecting fields (routes also set
``response_model_exclude_unset=True``).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    """Standard error payload returned for 4xx/5xx responses."""

    error: str = Field(
        ...,
        description="Human-readable explanation of the error.",
        examples=["Date must be in YYYY-MM-DD form and not after today."],
    )


class WaitingResponse(BaseModel):
    """Returned with HTTP 200 when the service is running but today's data is not ready yet."""

    status: Literal["waiting"] = Field(
        ...,
        description="Indicates the requested payload is not available yet.",
        examples=["waiting"],
    )
    message: str = Field(
        ...,
        description="Reason why data or forecast is not yet available.",
        examples=["Today's forecast has not been prepared yet."],
    )


class HealthResponse(BaseModel):
    """Health check response for ``GET /``."""

    status: Literal["ok"] = Field(
        ...,
        description="Service health status.",
        examples=["ok"],
    )
    service: str = Field(
        ...,
        description="Service name.",
        examples=["EPİAŞ Energy Direction Forecast API"],
    )
    version: str = Field(
        ...,
        description="API version string.",
        examples=["1.0.0"],
    )
    fetched_at: str | None = Field(
        default=None,
        description="ISO-8601 timestamp (Europe/Istanbul) of the latest stored fetch; null if none yet.",
        examples=["2026-12-28T14:05:00+03:00"],
    )
    data_age_minutes: int | None = Field(
        default=None,
        description="Age of the latest stored data in whole minutes; null if no valid timestamp.",
        examples=[5],
    )
    data_fresh: bool = Field(
        default=False,
        description="True when the stored data is within the configured freshness window.",
        examples=[True],
    )


class ConfidenceBucket(BaseModel):
    """Walk-forward accuracy bucket grouped by predicted confidence."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")

    from_: float | None = Field(
        default=None,
        alias="from",
        description="Lower bound of predicted direction confidence (0.5–1.0).",
        examples=[0.6],
    )
    to: float | None = Field(
        default=None,
        description="Upper bound of predicted direction confidence (0.5–1.0).",
        examples=[0.7],
    )
    n: int | None = Field(
        default=None,
        description="Number of historical hours in this confidence bucket.",
        examples=[15494],
    )
    accuracy: float | None = Field(
        default=None,
        description="Observed direction accuracy (0–1) in this bucket.",
        examples=[0.6433],
    )


class ModelInfo(BaseModel):
    """Metadata and walk-forward validation metrics for the forecast model."""

    model_config = ConfigDict(extra="allow")

    type: str | None = Field(
        default=None,
        description="Model type identifier (null when falling back to the 7-day baseline).",
        examples=["logistic_regression"],
    )
    trained_at: str | None = Field(
        default=None,
        description="ISO-8601 timestamp when the model was trained.",
        examples=["2026-12-23T06:44:50"],
    )
    walk_forward_accuracy: float | None = Field(
        default=None,
        description="Out-of-sample walk-forward direction accuracy (0–1).",
        examples=[0.6508],
    )
    baseline_accuracy: float | None = Field(
        default=None,
        description="Walk-forward accuracy (0–1) of the 7-day net mean baseline (may be null).",
        examples=[0.5998],
    )
    accuracy_by_confidence: list[ConfidenceBucket] | None = Field(
        default=None,
        description="Walk-forward accuracy broken down by predicted confidence bucket.",
    )


class ReasonParts(BaseModel):
    """Numeric inputs that explain an hourly forecast."""

    model_config = ConfigDict(extra="allow")

    baseline_mw: float | None = Field(
        default=None,
        description="Mean realized net balancing instruction (MW) for this hour over the last 7 days.",
        examples=[-125.4],
    )
    baseline_days: int | None = Field(
        default=None,
        description="Number of valid past days (0–7) included in baseline_mw.",
        examples=[7],
    )
    probability: float | None = Field(
        default=None,
        description="Model probability (0–1) of energy deficit; null without a trained model.",
        examples=[0.6412],
    )
    horizon_h: int | None = Field(
        default=None,
        description="Forecast horizon in hours ahead from reference hour; null without a model.",
        examples=[3],
    )
    missing_features: int | None = Field(
        default=None,
        description="Count of missing input features for this hour; null without a model.",
        examples=[0],
    )
    physical_mw: float | None = Field(
        default=None,
        description=(
            "Physical deviation without solar in MW: (consumption - LEP) - (generation - DPP). "
            "Null when any source series is missing."
        ),
        examples=[84.2],
    )
    outage_mw: float | None = Field(
        default=None,
        description="Average load (MW) affected by planned and unplanned outages during this hour.",
        examples=[12.5],
    )


class HourlyPrediction(BaseModel):
    """Forecast and realized metrics for one hour in Europe/Istanbul time."""

    model_config = ConfigDict(extra="allow")

    hour: str = Field(
        ...,
        description="Hour key in Europe/Istanbul time (YYYY-MM-DDTHH).",
        examples=["2026-12-28T14"],
    )
    is_forecast: bool | None = Field(
        default=None,
        description="True when EPİAŞ has not published the realized system direction for this hour yet.",
        examples=[True],
    )
    forecast_delta_mw: float | None = Field(
        default=None,
        description=(
            "Signed forecast balancing delta in MW. Positive indicates deficit (up-regulation), "
            "negative indicates surplus (down-regulation). Prices in upstream datasets are TL/MWh."
        ),
        examples=[142.85],
    )
    forecast_direction: Literal["deficit", "surplus", "balanced"] | None = Field(
        default=None,
        description="Predicted grid direction derived from forecast_delta_mw.",
        examples=["deficit"],
    )
    deficit_probability: float | None = Field(
        default=None,
        description="Probability (0–1) of system deficit; null when running baseline fallback.",
        examples=[0.6412],
    )
    realized_delta_mw: float | None = Field(
        default=None,
        description="Realized net balancing instruction (YAL - YAT) in MW; null until published.",
        examples=[None],
    )
    realized_direction: str | None = Field(
        default=None,
        description="Realized EPİAŞ system direction string; null until published.",
        examples=[None],
    )
    physical_delta_mw: float | None = Field(
        default=None,
        description="Physical deviation without solar in MW (informational); null when inputs are missing.",
        examples=[84.2],
    )
    outage_mw: float | None = Field(
        default=None,
        description="Average outage load affecting this hour in MW (converted from kW / 1000).",
        examples=[12.5],
    )
    lep_mw: float | None = Field(
        default=None,
        description="EPİAŞ load estimation plan (LEP) in MW; null when unavailable.",
        examples=[38420.0],
    )
    dpp_mw: float | None = Field(
        default=None,
        description="EPİAŞ day-ahead production plan (DPP) total in MW; null when unavailable.",
        examples=[38190.0],
    )
    plan_delta_mw: float | None = Field(
        default=None,
        description="Difference between LEP and DPP in MW (lep_mw - dpp_mw); null if either is missing.",
        examples=[230.0],
    )
    reason_parts: ReasonParts | None = Field(
        default=None,
        description="Underlying numeric components used to form this hour's forecast.",
    )


class PredictionResponse(BaseModel):
    """24-hour energy direction forecast returned by ``GET /api/v1/prediction``."""

    model_config = ConfigDict(extra="allow")

    model: ModelInfo | None = Field(
        default=None,
        description="Model metadata and validation stats; null when using the 7-day baseline fallback.",
    )
    stale_fields: list[str] | None = Field(
        default=None,
        description="Names of upstream EPİAŞ datasets that were stale during calculation.",
        examples=[[]],
    )
    historical_baselines_mw: dict[str, float] | None = Field(
        default=None,
        description=(
            "Per-hour ('00'–'23', Europe/Istanbul) 7-day mean realized net balancing instruction in MW."
        ),
        examples=[{"00": -95.2, "01": -110.4}],
    )
    hourly_predictions: list[HourlyPrediction] | None = Field(
        default=None,
        description="Hourly forecast entries (00–23) in Europe/Istanbul time.",
    )
    calculated_at: str | None = Field(
        default=None,
        description="ISO-8601 timestamp (Europe/Istanbul) when the forecast was calculated.",
        examples=["2026-12-28T14:05:00+03:00"],
    )


class RawDatasetResponse(BaseModel):
    """Outer envelope for raw EPİAŞ datasets (items are passed through without strict validation).

    Prices (PTF/SMF) in finance datasets are reported in TL/MWh, load/generation
    quantities in MW, and outage ``hourlyLoadAvg`` in kW. Timestamps use
    Europe/Istanbul time.
    """

    model_config = ConfigDict(extra="allow")

    items: list[Any] | None = Field(
        default=None,
        description="List of raw EPİAŞ records (structure varies by dataset; items are not strictly validated).",
    )
    body: dict[str, Any] | list[Any] | None = Field(
        default=None,
        description="Optional raw EPİAŞ response body wrapper when present.",
    )
    statistics: dict[str, Any] | None = Field(
        default=None,
        description="Optional upstream summary statistics block.",
    )
