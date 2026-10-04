"""Deterministic Analytical Computation Engine.

Executes mathematical, statistical, time-series, anomaly detection, and forecasting
operations without relying on LLMs for calculations.
"""

from __future__ import annotations

import math
from typing import Any

from app.analytics.schemas import (
    AnomalyPoint,
    ForecastSeriesPoint,
    InsightEvidence,
)


class AnalyticsEngine:
    """High-precision deterministic analytics and evidence computation."""

    # ── 0. Explicit Full-Precision Aggregation ──────────────────────────────────

    @classmethod
    def aggregate_dataset(
        cls,
        rows: list[dict[str, Any]],
        dimension: str,
        measure: str,
        aggregation: str = "sum",  # sum, avg, min, max, count, median
    ) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        """Deterministically aggregate dataset by dimension with constituent row tracking.

        Calculations are performed at full precision without early rounding.
        Constituent records are preserved per category in records_by_group for auditability.
        """
        agg = (aggregation or "sum").lower().strip()
        grouped_records: dict[str, list[dict[str, Any]]] = {}
        grouped_values: dict[str, list[float]] = {}

        for r in rows:
            dim_val = str(r.get(dimension, "Unknown"))
            grouped_records.setdefault(dim_val, []).append(r)

            val = r.get(measure)
            if val is not None:
                try:
                    vf = float(val)
                    if not (math.isnan(vf) or math.isinf(vf)):
                        grouped_values.setdefault(dim_val, []).append(vf)
                except (ValueError, TypeError):
                    pass

        aggregated_rows: list[dict[str, Any]] = []
        for dim_val, recs in grouped_records.items():
            vals = grouped_values.get(dim_val, [])
            count = len(recs)
            computed_val: float | int = 0

            if agg == "count":
                computed_val = count
            elif not vals:
                computed_val = 0
            elif agg == "sum":
                computed_val = sum(vals)
            elif agg in ("avg", "mean"):
                computed_val = sum(vals) / len(vals)
            elif agg == "min":
                computed_val = min(vals)
            elif agg == "max":
                computed_val = max(vals)
            elif agg == "median":
                s_vals = sorted(vals)
                n = len(s_vals)
                computed_val = s_vals[n // 2] if n % 2 == 1 else (s_vals[n // 2 - 1] + s_vals[n // 2]) / 2.0
            else:
                computed_val = sum(vals)

            row_dict = {
                dimension: dim_val,
                measure: computed_val,
                "_count": count,
                "_aggregation": agg,
            }
            aggregated_rows.append(row_dict)

        return aggregated_rows, grouped_records

    # ── 1. Descriptive Statistics & Distribution ──────────────────────────────

    @classmethod
    def compute_descriptive_stats(
        cls,
        rows: list[dict[str, Any]],
        column: str,
    ) -> dict[str, Any]:
        """Compute mean, median, std_dev, quartiles, IQR, and histogram bins."""
        vals: list[float] = []
        for r in rows:
            v = r.get(column)
            if v is not None:
                try:
                    vf = float(v)
                    if not (math.isnan(vf) or math.isinf(vf)):
                        vals.append(vf)
                except (ValueError, TypeError):
                    continue

        if not vals:
            return {
                "count": 0,
                "mean": None,
                "median": None,
                "std_dev": None,
                "min": None,
                "max": None,
                "q25": None,
                "q75": None,
                "iqr": None,
                "bins": [],
            }

        vals.sort()
        n = len(vals)
        mean_val = sum(vals) / n

        # Median
        if n % 2 == 1:
            median_val = vals[n // 2]
        else:
            median_val = (vals[n // 2 - 1] + vals[n // 2]) / 2.0

        # Variance & Standard Deviation
        variance = sum((x - mean_val) ** 2 for x in vals) / (n - 1) if n > 1 else 0.0
        std_dev = math.sqrt(variance)

        # Quartiles
        q25 = cls._percentile(vals, 25)
        q75 = cls._percentile(vals, 75)
        iqr = q75 - q25

        # Histogram bins (Freedman-Diaconis or Sturges rule)
        bins = cls._generate_histogram_bins(vals)

        return {
            "count": n,
            "mean": round(mean_val, 2),
            "median": round(median_val, 2),
            "std_dev": round(std_dev, 2),
            "min": round(vals[0], 2),
            "max": round(vals[-1], 2),
            "q25": round(q25, 2),
            "q75": round(q75, 2),
            "iqr": round(iqr, 2),
            "bins": bins,
        }

    # ── 2. Correlation Analysis ───────────────────────────────────────────────

    @classmethod
    def compute_correlation(
        cls,
        rows: list[dict[str, Any]],
        col_x: str,
        col_y: str,
    ) -> dict[str, Any]:
        """Compute Pearson correlation coefficient between two numeric measures."""
        pairs: list[tuple[float, float]] = []
        for r in rows:
            vx, vy = r.get(col_x), r.get(col_y)
            if vx is not None and vy is not None:
                try:
                    fx, fy = float(vx), float(vy)
                    if not (math.isnan(fx) or math.isinf(fx) or math.isnan(fy) or math.isinf(fy)):
                        pairs.append((fx, fy))
                except (ValueError, TypeError):
                    continue

        n = len(pairs)
        if n < 3:
            return {
                "coefficient": None,
                "strength": "insufficient_data",
                "sample_size": n,
            }

        xs = [p[0] for p in pairs]
        ys = [p[1] for p in pairs]
        mean_x = sum(xs) / n
        mean_y = sum(ys) / n

        num = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
        den_x = math.sqrt(sum((x - mean_x) ** 2 for x in xs))
        den_y = math.sqrt(sum((y - mean_y) ** 2 for y in ys))

        if den_x == 0 or den_y == 0:
            return {"coefficient": 0.0, "strength": "no_variance", "sample_size": n}

        r = num / (den_x * den_y)
        r = max(min(r, 1.0), -1.0)

        # Classify strength
        abs_r = abs(r)
        if abs_r >= 0.7:
            direction = "positive" if r > 0 else "negative"
            strength = f"strong_{direction}"
        elif abs_r >= 0.4:
            direction = "positive" if r > 0 else "negative"
            strength = f"moderate_{direction}"
        elif abs_r >= 0.2:
            direction = "positive" if r > 0 else "negative"
            strength = f"weak_{direction}"
        else:
            strength = "negligible"

        return {
            "coefficient": round(r, 4),
            "strength": strength,
            "sample_size": n,
        }

    # ── 3. Time Series & Growth ───────────────────────────────────────────────

    @classmethod
    def compute_time_series_trend(
        cls,
        rows: list[dict[str, Any]],
        time_col: str,
        measure_col: str,
    ) -> dict[str, Any]:
        """Compute chronological trend, total growth, and YoY / period deltas."""
        parsed: list[tuple[str, float]] = []
        for r in rows:
            t, v = r.get(time_col), r.get(measure_col)
            if t is not None and v is not None:
                try:
                    vf = float(v)
                    parsed.append((str(t), vf))
                except (ValueError, TypeError):
                    continue

        if not parsed:
            return {"trend_direction": "flat", "delta_percentage": 0.0, "periods": 0}

        # Sort chronologically by time string
        parsed.sort(key=lambda item: item[0])
        n = len(parsed)

        first_val = parsed[0][1]
        last_val = parsed[-1][1]

        delta = last_val - first_val
        delta_pct = (delta / first_val * 100.0) if first_val != 0 else 0.0

        direction = "up" if delta > 0 else ("down" if delta < 0 else "flat")

        return {
            "trend_direction": direction,
            "delta_absolute": round(delta, 2),
            "delta_percentage": round(delta_pct, 2),
            "first_period": parsed[0][0],
            "last_period": parsed[-1][0],
            "first_value": round(first_val, 2),
            "last_value": round(last_val, 2),
            "periods": n,
        }

    # ── 4. Anomaly & Outlier Detection ────────────────────────────────────────

    @classmethod
    def detect_anomalies(
        cls,
        rows: list[dict[str, Any]],
        measure_col: str,
        id_col: str | None = None,
    ) -> list[AnomalyPoint]:
        """Detect outliers using IQR fence and z-score methods."""
        vals: list[tuple[Any, float]] = []
        for idx, r in enumerate(rows):
            ident = r.get(id_col) if id_col else idx
            v = r.get(measure_col)
            if v is not None:
                try:
                    vf = float(v)
                    if not (math.isnan(vf) or math.isinf(vf)):
                        vals.append((ident, vf))
                except (ValueError, TypeError):
                    continue

        if len(vals) < 4:
            return []

        numbers = [v[1] for v in vals]
        mean_v = sum(numbers) / len(numbers)
        variance = sum((x - mean_v) ** 2 for x in numbers) / (len(numbers) - 1)
        std_v = math.sqrt(variance) if variance > 0 else 0.0

        numbers_sorted = sorted(numbers)
        q25 = cls._percentile(numbers_sorted, 25)
        q75 = cls._percentile(numbers_sorted, 75)
        iqr = q75 - q25
        lower_fence = q25 - 1.5 * iqr
        upper_fence = q75 + 1.5 * iqr

        anomalies: list[AnomalyPoint] = []
        for ident, val in vals:
            is_iqr_outlier = val < lower_fence or val > upper_fence
            z = (val - mean_v) / std_v if std_v > 0 else 0.0
            is_z_outlier = abs(z) >= 2.5

            if is_iqr_outlier or is_z_outlier:
                sev = "critical" if abs(z) >= 3.5 else ("high" if abs(z) >= 2.5 else "medium")
                anomalies.append(
                    AnomalyPoint(
                        identifier=ident,
                        observed_value=round(val, 2),
                        expected_value=round(mean_v, 2),
                        severity=sev,
                        z_score=round(z, 2),
                        reason=f"Exceeds expected bound [{round(lower_fence, 1)}, {round(upper_fence, 1)}]",
                    )
                )

        return anomalies

    # ── 5. Time Series Forecasting ────────────────────────────────────────────

    @classmethod
    def forecast_time_series(
        cls,
        rows: list[dict[str, Any]],
        time_col: str,
        measure_col: str,
        horizon: int = 2,
        confidence_level: float = 0.95,
    ) -> list[ForecastSeriesPoint]:
        """Double Exponential Smoothing (Holt's linear trend) with confidence corridor."""
        series_data: list[tuple[str, float]] = []
        for r in rows:
            t, v = r.get(time_col), r.get(measure_col)
            if t is not None and v is not None:
                try:
                    vf = float(v)
                    series_data.append((str(t), vf))
                except (ValueError, TypeError):
                    continue

        if not series_data:
            return []

        series_data.sort(key=lambda x: x[0])
        n = len(series_data)

        # Output historical observed points
        result: list[ForecastSeriesPoint] = [
            ForecastSeriesPoint(
                timestamp=t,
                status="observed",
                value=round(val, 2),
            )
            for t, val in series_data
        ]

        if n < 2:
            return result

        # Holt's linear trend smoothing: alpha=0.5, beta=0.3
        alpha = 0.5
        beta = 0.3

        level = series_data[0][1]
        trend = series_data[1][1] - series_data[0][1]

        residuals: list[float] = []
        for i in range(1, n):
            val = series_data[i][1]
            last_level = level
            level = alpha * val + (1 - alpha) * (level + trend)
            trend = beta * (level - last_level) + (1 - beta) * trend
            pred = last_level + trend
            residuals.append(val - pred)

        std_err = (
            math.sqrt(sum(r**2 for r in residuals) / len(residuals))
            if residuals
            else 0.05 * abs(level)
        )

        # z multiplier for confidence interval (95% -> 1.96, 90% -> 1.645, 80% -> 1.28)
        z_multiplier = 1.96 if confidence_level >= 0.94 else (1.645 if confidence_level >= 0.89 else 1.28)

        # Derive next time step label
        last_t = series_data[-1][0]
        for step in range(1, horizon + 1):
            next_t = cls._next_period_label(last_t, step)
            proj_val = level + step * trend
            margin = z_multiplier * std_err * math.sqrt(step)

            result.append(
                ForecastSeriesPoint(
                    timestamp=next_t,
                    status="predicted",
                    value=round(proj_val, 2),
                    lower_bound=round(proj_val - margin, 2),
                    upper_bound=round(proj_val + margin, 2),
                )
            )

        return result

    # ── 6. Evidence Extraction ────────────────────────────────────────────────

    @classmethod
    def extract_evidence(
        cls,
        metric: str,
        rows: list[dict[str, Any]],
        dimension: str | None = None,
    ) -> InsightEvidence:
        """Extract structured numeric evidence verifying an analytical statement."""
        vals: list[Any] = []
        periods: list[str] = []

        for r in rows:
            v = r.get(metric)
            if v is not None:
                try:
                    vals.append(round(float(v), 2))
                except (ValueError, TypeError):
                    vals.append(v)
            if dimension and r.get(dimension) is not None:
                periods.append(str(r.get(dimension)))

        baseline = vals[0] if vals else None
        target = vals[-1] if vals else None
        delta_pct = None
        if (
            baseline is not None
            and target is not None
            and isinstance(baseline, (int, float))
            and isinstance(target, (int, float))
            and baseline != 0
        ):
            delta_pct = round(((target - baseline) / baseline) * 100.0, 2)

        return InsightEvidence(
            metric=metric,
            dimension=dimension,
            period=[periods[0], periods[-1]] if len(periods) >= 2 else periods,
            values=vals[:10],  # sample values
            baseline=baseline,
            target=target,
            delta_percentage=delta_pct,
            sample_size=len(rows),
        )

    # ── Internal Helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _percentile(sorted_vals: list[float], percent: float) -> float:
        if not sorted_vals:
            return 0.0
        k = (len(sorted_vals) - 1) * (percent / 100.0)
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return sorted_vals[int(k)]
        return sorted_vals[int(f)] * (c - k) + sorted_vals[int(c)] * (k - f)

    @classmethod
    def _format_compact_bound(cls, v: float) -> str:
        """Format number cleanly for chart labels (e.g. 50K, 1.2M, 15)."""
        abs_v = abs(v)
        if abs_v >= 1_000_000:
            return f"{v / 1_000_000:.1f}M".replace(".0M", "M")
        if abs_v >= 1_000:
            return f"{v / 1_000:.1f}K".replace(".0K", "K")
        if abs(v - round(v)) < 1e-4:
            return str(int(round(v)))
        return f"{v:.1f}"

    @classmethod
    def _generate_histogram_bins(cls, vals: list[float], num_bins: int = 5) -> list[dict[str, Any]]:
        if not vals:
            return []
        min_v = vals[0]
        max_v = vals[-1]
        if min_v == max_v:
            return [{
                "bin_start": min_v,
                "bin_end": max_v,
                "label": cls._format_compact_bound(min_v),
                "count": len(vals),
                "frequency": len(vals),
            }]

        step = (max_v - min_v) / num_bins
        bins = []
        for i in range(num_bins):
            start = min_v + i * step
            end = min_v + (i + 1) * step
            count = sum(1 for v in vals if (start <= v < end) or (i == num_bins - 1 and v == end))
            lbl_start = cls._format_compact_bound(start)
            lbl_end = cls._format_compact_bound(end)
            bins.append({
                "bin_start": round(start, 2),
                "bin_end": round(end, 2),
                "label": f"{lbl_start} – {lbl_end}",
                "count": count,
                "frequency": count,
            })
        return bins

    @staticmethod
    def _next_period_label(last_period: str, step: int) -> str:
        # Check if 4-digit year e.g. "2024"
        if last_period.isdigit() and len(last_period) == 4:
            return str(int(last_period) + step)
        # Check if year-month e.g. "2024-10"
        if "-" in last_period and len(last_period.split("-")) == 2:
            parts = last_period.split("-")
            if parts[0].isdigit() and parts[1].isdigit():
                y, m = int(parts[0]), int(parts[1])
                total_m = m + step
                y_new = y + (total_m - 1) // 12
                m_new = ((total_m - 1) % 12) + 1
                return f"{y_new:04d}-{m_new:02d}"
        return f"{last_period} +{step}"
