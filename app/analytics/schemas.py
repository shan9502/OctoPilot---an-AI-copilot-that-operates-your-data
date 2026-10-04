"""Canonical Analytics Contract — Version analytics.v1.

Defines the stable, validated analytical response structure.
The backend owns the analytical semantics and output contract;
the frontend owns presentation and rendering.
"""

from __future__ import annotations

from enum import Enum
import math
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


# ── Enumerations ─────────────────────────────────────────────────────────────


class AnalyticsStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FALLBACK = "fallback"
    ERROR = "error"


class ArtifactType(str, Enum):
    KPI = "kpi"
    CHART = "chart"
    TABLE = "table"
    FORECAST = "forecast"
    ANOMALY = "anomaly"
    RECOMMENDATION = "recommendation"
    EXPORT = "export"


class ChartType(str, Enum):
    LINE = "line"
    STEPPED_LINE = "stepped_line"
    BAR = "bar"
    HORIZONTAL_BAR = "horizontal_bar"
    AREA = "area"
    STACKED_AREA = "stacked_area"
    SCATTER = "scatter"
    BUBBLE = "bubble"
    HISTOGRAM = "histogram"
    HEATMAP = "heatmap"
    BOX_PLOT = "box_plot"
    PIE = "pie"
    DONUT = "donut"
    COMBO = "combo"
    FUNNEL = "funnel"
    TIME_SERIES = "time_series"
    GEO_MAP = "geo_map"
    TABLE = "table"


class EncodingDataType(str, Enum):
    QUANTITATIVE = "quantitative"
    NOMINAL = "nominal"
    ORDINAL = "ordinal"
    TEMPORAL = "temporal"


class InsightSeverity(str, Enum):
    INFO = "info"
    POSITIVE = "positive"
    WARNING = "warning"
    CRITICAL = "critical"


# ── Dataset Model ────────────────────────────────────────────────────────────


class DatasetPayload(BaseModel):
    """Normalized tabular dataset backing analytical artifacts."""

    columns: list[str] = Field(default_factory=list, description="Column names in order")
    dtypes: dict[str, str] = Field(
        default_factory=dict,
        description="Inferred data types: numeric, integer, float, string, temporal, boolean",
    )
    rows: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Records represented as dictionaries mapping column names to values",
    )
    row_count: int = Field(default=0, description="Total count of rows in the payload")

    @model_validator(mode="after")
    def sync_row_count_and_columns(self) -> DatasetPayload:
        if not self.row_count and self.rows:
            self.row_count = len(self.rows)
        if not self.columns and self.rows:
            self.columns = list(self.rows[0].keys())
        return self


# ── Standard Visualization Specification Models ─────────────────────────────


class AxisSpec(BaseModel):
    """Specification of an axis in the standard loosely-coupled visualization contract."""

    field: str
    label: str | None = None
    type: str = "nominal"  # nominal, quantitative, temporal, ordinal
    format: str | None = None  # currency, percent, compact, date
    scale: str | None = None  # linear, log, band, time


class SeriesSpec(BaseModel):
    """Specification of a visual series (e.g. for combo charts, multi-series, stacked)."""

    name: str
    field: str
    type: str = "bar"  # bar, line, area, scatter
    y_axis_id: str = "left"  # left, right
    color: str | None = None
    stack_id: str | None = None


class FilterSpec(BaseModel):
    """Specification of an applied filter."""

    field: str
    operator: str = "eq"  # eq, ne, gt, gte, lt, lte, in
    value: Any = None


class FormattingSpec(BaseModel):
    """Presentation-layer formatting instructions."""

    is_currency: bool = False
    unit: str | None = None
    precision: int = 2
    compact: bool = True
    date_format: str | None = None
    color_theme: str | None = None


class InteractionSpec(BaseModel):
    """Interactive capabilities configured on the visualization."""

    tooltip: bool = True
    hover: bool = True
    zoom_pan: bool = False
    brush: bool = False
    legend: bool = True
    filter: bool = False
    drill_down: bool = False
    selectable_series: bool = True


class ConditionalFormatRule(BaseModel):
    """Formatting rule for data table cells."""

    field: str
    rule_type: str = "threshold"  # threshold, color_scale, badge, bar
    threshold: float | None = None
    min_color: str | None = None
    max_color: str | None = None
    status_map: dict[str, str] | None = None


# ── Visual Encodings (Backward-Compatible) ───────────────────────────────────


class EncodingField(BaseModel):
    """Specification of a visual channel mapped to a dataset field."""

    field: str
    type: EncodingDataType = EncodingDataType.NOMINAL
    title: str | None = None
    aggregate: str | None = None  # sum, avg, count, min, max, median
    format: str | None = None  # currency, percent, date:YYYY-MM, integer


class ChartEncoding(BaseModel):
    """Semantic mapping from data dimensions and measures to visual channels."""

    x: EncodingField
    y: EncodingField
    series: EncodingField | None = None
    color: EncodingField | None = None
    size: EncodingField | None = None
    category: EncodingField | None = None
    y2: EncodingField | None = None  # Secondary y-axis for combo charts


class GracefulFallbackSpec(BaseModel):
    """Fallback instructions for frontend renderers if an artifact cannot be drawn."""

    chart_type: Literal["table", "kpi", "raw"] = "table"
    reason: str | None = None


class ProvenanceSpec(BaseModel):
    """Deterministic mathematical provenance and auditability for visual artifacts."""

    source_columns: list[str] = Field(default_factory=list, description="Original source database columns")
    dimensions: list[str] = Field(default_factory=list, description="Grouping and categorical dimension keys")
    measures: list[str] = Field(default_factory=list, description="Aggregated metric columns")
    aggregation: str = "none"  # sum, avg, min, max, count, median, none, sql_preaggregated
    raw_row_count: int = 0
    aggregated_row_count: int = 0
    calculation_method: str = "deterministic"
    filters_applied: list[str] = Field(default_factory=list)
    records_by_group: dict[str, list[dict[str, Any]]] | None = Field(
        default=None, description="Exact underlying records mapped to each visual group for auditability"
    )


# ── Artifact Definitions ─────────────────────────────────────────────────────


class BaseArtifact(BaseModel):
    """Base class for all composable analytical artifacts."""

    id: str = Field(default_factory=lambda: f"art_{uuid4().hex[:8]}")
    type: ArtifactType
    title: str
    description: str | None = None
    is_estimate: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class KPIDelta(BaseModel):
    """Comparative delta for a metric."""

    value: float
    direction: Literal["up", "down", "flat"] = "flat"
    comparison: str = "vs previous period"  # e.g. "vs 2023", "vs target"


class KPIArtifact(BaseArtifact):
    """High-level summary metric or card."""

    type: Literal[ArtifactType.KPI] = ArtifactType.KPI
    value: float | int | str
    unit: str | None = None  # USD, %, count, etc.
    target: float | int | None = None
    delta: KPIDelta | None = None


class ChartArtifact(BaseArtifact):
    """Visual chart specification.

    Frontend selects charting implementation based on standard loosely-coupled
    specification: chart_type, title, x_axis, y_axis, series, dimensions,
    filters, aggregation, formatting, interactions, data, insights.
    """

    type: Literal[ArtifactType.CHART] = ArtifactType.CHART
    chart_type: ChartType = ChartType.BAR
    dataset_ref: str = "default"
    encoding: ChartEncoding = Field(default_factory=lambda: ChartEncoding(
        x=EncodingField(field="x"),
        y=EncodingField(field="y"),
    ))
    fallback: GracefulFallbackSpec = Field(
        default_factory=lambda: GracefulFallbackSpec(chart_type="table")
    )

    # Standard loosely-coupled visualization contract
    x_axis: AxisSpec | None = None
    y_axis: AxisSpec | None = None
    y2_axis: AxisSpec | None = None
    series: list[SeriesSpec] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    filters: list[FilterSpec] = Field(default_factory=list)
    aggregation: str | None = None
    formatting: FormattingSpec | None = None
    interactions: InteractionSpec = Field(default_factory=InteractionSpec)
    data: list[dict[str, Any]] | None = None
    insights: list[str] = Field(default_factory=list)
    orientation: Literal["vertical", "horizontal"] = "vertical"
    provenance: ProvenanceSpec | None = None

    @model_validator(mode="after")
    def sync_encoding_and_axes(self) -> ChartArtifact:
        # 1. If encoding provided and x_axis/y_axis not set, auto-populate x_axis/y_axis
        if self.encoding:
            if not self.x_axis and self.encoding.x:
                self.x_axis = AxisSpec(
                    field=self.encoding.x.field,
                    label=self.encoding.x.title,
                    type=self.encoding.x.type.value if hasattr(self.encoding.x.type, "value") else str(self.encoding.x.type),
                    format=self.encoding.x.format,
                )
            if not self.y_axis and self.encoding.y:
                self.y_axis = AxisSpec(
                    field=self.encoding.y.field,
                    label=self.encoding.y.title,
                    type=self.encoding.y.type.value if hasattr(self.encoding.y.type, "value") else str(self.encoding.y.type),
                    format=self.encoding.y.format,
                )
        # 2. If x_axis/y_axis provided and encoding is default, populate encoding
        if self.x_axis and self.y_axis:
            if not self.encoding or self.encoding.x.field == "x":
                self.encoding = ChartEncoding(
                    x=EncodingField(field=self.x_axis.field, title=self.x_axis.label),
                    y=EncodingField(field=self.y_axis.field, title=self.y_axis.label),
                )
        return self


class TableArtifact(BaseArtifact):
    """Structured analytical table artifact with conditional formatting support."""

    type: Literal[ArtifactType.TABLE] = ArtifactType.TABLE
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    sort_by: str | None = None
    sort_direction: Literal["asc", "desc"] = "asc"
    conditional_formats: list[ConditionalFormatRule] = Field(default_factory=list)
    provenance: ProvenanceSpec | None = None


class ForecastSeriesPoint(BaseModel):
    """Single point in a time series forecast."""

    timestamp: str  # ISO-8601 string or period identifier
    status: Literal["observed", "predicted", "estimated", "projected"] = "predicted"
    value: float
    lower_bound: float | None = None
    upper_bound: float | None = None

    @field_validator("value", "lower_bound", "upper_bound")
    @classmethod
    def check_finite_numbers(cls, v: float | None) -> float | None:
        if v is not None and (math.isnan(v) or math.isinf(v)):
            raise ValueError("Forecast values must be finite numbers (no NaN or Inf)")
        return v


class ForecastArtifact(BaseArtifact):
    """Specialized contract for time series forecasts and predictions."""

    type: Literal[ArtifactType.FORECAST] = ArtifactType.FORECAST
    is_estimate: bool = True
    time_dimension: str
    measure: str
    horizon: int = Field(default=1, description="Forecast horizon steps")
    confidence_level: float = Field(default=0.95, ge=0.5, le=0.99)
    model_method: str = "exponential_smoothing"  # e.g., holt_winters, linear_projection
    training_period: list[str] | None = None
    series: list[ForecastSeriesPoint] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)
    fallback: GracefulFallbackSpec = Field(
        default_factory=lambda: GracefulFallbackSpec(chart_type="table")
    )


class AnomalyPoint(BaseModel):
    """Anomalous data record."""

    identifier: str | int
    observed_value: float
    expected_value: float | None = None
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    z_score: float | None = None
    reason: str | None = None


class AnomalyArtifact(BaseArtifact):
    """Detected outliers or anomalies."""

    type: Literal[ArtifactType.ANOMALY] = ArtifactType.ANOMALY
    measure: str
    dimension: str | None = None
    anomaly_count: int = 0
    anomalous_points: list[AnomalyPoint] = Field(default_factory=list)
    detection_method: str = "iqr_fence"  # z_score, iqr_fence, isolation


class RecommendationArtifact(BaseArtifact):
    """Evidence-backed actionable recommendation."""

    type: Literal[ArtifactType.RECOMMENDATION] = ArtifactType.RECOMMENDATION
    text: str
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    suggested_action: str | None = None


class ExportArtifact(BaseArtifact):
    """File download artifact (CSV, Excel)."""

    type: Literal[ArtifactType.EXPORT] = ArtifactType.EXPORT
    format: Literal["csv", "excel"] = "csv"
    filename: str
    row_count: int = 0
    download_url: str | None = None
    content_base64: str | None = None


# Discriminated union of artifacts
Artifact = (
    KPIArtifact
    | ChartArtifact
    | TableArtifact
    | ForecastArtifact
    | AnomalyArtifact
    | RecommendationArtifact
    | ExportArtifact
)


# ── Evidence-Backed Insights ─────────────────────────────────────────────────


class InsightEvidence(BaseModel):
    """Data proof backing an analytical claim."""

    metric: str = Field(..., description="Target measure verified in data")
    dimension: str | None = None
    period: list[str] | None = None
    values: list[Any] = Field(default_factory=list)
    baseline: Any | None = None
    target: Any | None = None
    delta_percentage: float | None = None
    sample_size: int | None = None


class InsightPayload(BaseModel):
    """Evidence-backed analytical insight."""

    id: str = Field(default_factory=lambda: f"ins_{uuid4().hex[:8]}")
    type: Literal["insight"] = "insight"
    text: str
    severity: InsightSeverity = InsightSeverity.INFO
    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Statistical confidence interval/level when formally computed; None for descriptive assertions",
    )
    evidence: InsightEvidence


# ── Canonical Analytics Result ───────────────────────────────────────────────


class AnalyticsMetadata(BaseModel):
    """Diagnostic execution metadata."""

    skills_invoked: list[str] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    sample_size: int = 0
    execution_time_ms: float = 0.0
    supported_chart_types: list[str] = Field(
        default_factory=lambda: [ct.value for ct in ChartType]
    )
    capabilities: list[str] = Field(
        default_factory=lambda: [
            "kpi",
            "time_series",
            "distribution",
            "correlation",
            "forecasting",
            "anomaly_detection",
            "export_csv",
            "export_excel",
        ]
    )
    warnings: list[str] = Field(default_factory=list)


class AnalyticsResult(BaseModel):
    """Canonical, versioned analytics response contract (analytics.v1)."""

    schema_version: str = "analytics.v1"
    type: Literal["analytics_result"] = "analytics_result"
    status: AnalyticsStatus = AnalyticsStatus.SUCCESS

    dataset: DatasetPayload = Field(default_factory=DatasetPayload)
    artifacts: list[Artifact] = Field(default_factory=list)
    insights: list[InsightPayload] = Field(default_factory=list)
    metadata: AnalyticsMetadata = Field(default_factory=AnalyticsMetadata)

    def to_sanitized_dict(self) -> dict[str, Any]:
        """Convert to dict with NaN/Infinity sanitized for standard JSON serialization."""
        data = self.model_dump()
        return _sanitize_floats(data)


def _sanitize_floats(obj: Any) -> Any:
    """Recursively sanitize float NaN and Infinite values to None or string."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_floats(v) for v in obj]
    return obj
