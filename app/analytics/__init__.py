"""Analytics and Visualization subsystem.

Implements specialized analytics and visualization capabilities adhering to the
canonical analytics.v1 output contract, metadata-driven tool selection, and
evidence-backed validation.
"""

from __future__ import annotations

from app.analytics.schemas import (
    AnalyticsResult,
    AnalyticsStatus,
    Artifact,
    ChartArtifact,
    ChartType,
    DatasetPayload,
    ForecastArtifact,
    InsightEvidence,
    InsightPayload,
    KPIArtifact,
    TableArtifact,
)

__all__ = [
    "AnalyticsResult",
    "AnalyticsStatus",
    "Artifact",
    "ChartArtifact",
    "ChartType",
    "DatasetPayload",
    "ForecastArtifact",
    "InsightEvidence",
    "InsightPayload",
    "KPIArtifact",
    "TableArtifact",
]
