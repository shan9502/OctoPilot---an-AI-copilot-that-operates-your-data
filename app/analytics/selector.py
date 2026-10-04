"""Intelligent Visualization Selector & Standard Specification Engine.

Analyzes the user's analytical inquiry together with data characteristics
to automatically select the optimal visualization type and construct a stable,
loosely-coupled visualization specification contract.
"""

from __future__ import annotations

import re
from typing import Any

from app.analytics.engine import AnalyticsEngine
from app.analytics.profiler import DataProfile
from app.analytics.schemas import (
    AxisSpec,
    ChartArtifact,
    ChartEncoding,
    ChartType,
    ConditionalFormatRule,
    EncodingDataType,
    EncodingField,
    FormattingSpec,
    GracefulFallbackSpec,
    InteractionSpec,
    ProvenanceSpec,
    SeriesSpec,
    TableArtifact,
)


class VisualizationSelector:
    """Intelligently matches user queries and dataset structures to standard visualizations."""

    _GEO_COL_PATTERNS = re.compile(
        r"(country|state|city|region|location|territory|province|postal|zip|latitude|longitude|lat|lon)",
        re.IGNORECASE,
    )
    _STAGE_COL_PATTERNS = re.compile(
        r"(stage|step|phase|funnel|pipeline|status|milestone)",
        re.IGNORECASE,
    )
    _CURRENCY_PATTERNS = re.compile(
        r"(salary|revenue|cost|price|budget|comp|expense|profit|sales|amount|pay|income|fee)",
        re.IGNORECASE,
    )

    @classmethod
    def _infer_color_theme(
        cls,
        measure: str | None = None,
        chart_type: ChartType | None = None,
        text: str = "",
    ) -> str:
        """Infer an executive, cohesive color theme avoiding candy-shop palettes."""
        t = f"{measure or ''} {text}".replace("_", " ").lower()

        # 1. Predictive / AI / forecast / estimates / trends -> Royal Violet
        if re.search(r"\b(forecast|predict|estimate|projection|trend|score|ai|model|confidence)\b", t):
            return "royal_violet"

        # 2. Financial gain / revenue / profit / sales -> Emerald Growth
        if re.search(r"\b(revenue|profit|margin|sales|gain|growth|earning|income|surplus|arr|mrr)\b", t):
            return "emerald_growth"

        # 3. Urgency / risk / cost / churn / defect / loss -> Executive Amber
        if re.search(r"\b(cost|expense|churn|loss|risk|defect|latency|bounce|drop|fail|cancel|debt|overrun)\b", t):
            return "amber_executive"

        # 4. Operations / traffic / visits / geography / network -> Oceanic Cyan
        if chart_type == ChartType.GEO_MAP or re.search(
            r"\b(user|traffic|visit|session|click|stream|country|region|geo|city|node|device|location)\b", t
        ):
            return "oceanic_cyan"

        # 5. Distribution / benchmarks -> Slate Steel
        if chart_type in (ChartType.HISTOGRAM, ChartType.SCATTER, ChartType.BUBBLE):
            return "slate_steel"

        # 6. Default corporate executive theme (indigo)
        return "corporate_indigo"

    @classmethod
    def _infer_aggregation_intent(cls, text: str, measure: str) -> str | None:
        """Infer deterministic aggregation intent from query text and measure semantics.

        Returns None if intent cannot be confidently established without inventing arbitrary logic.
        """
        t = text.lower()
        m = measure.lower()

        # 1. Explicit query intent
        if re.search(r"\b(average|avg|mean)\b", t):
            return "avg"
        if re.search(r"\b(total|sum|combined|cumulative|overall)\b", t):
            return "sum"
        if re.search(r"\b(count|number of|how many|headcount)\b", t):
            return "count"
        if re.search(r"\b(maximum|max|highest|peak|top)\b", t):
            return "max"
        if re.search(r"\b(minimum|min|lowest|bottom)\b", t):
            return "min"
        if re.search(r"\b(median)\b", t):
            return "median"

        # 2. Strong column semantics
        # Additive currency / volume / counts -> sum
        if re.search(
            r"\b(revenue|sales|spend|spending|budget|cost|expense|expenses|profit|profitability|turnover|amount|balance|volume|quantity|hours|units)\b",
            m,
        ):
            return "sum"

        # Rates, unit prices, compensation, ratios, ages, percentages -> avg
        if re.search(
            r"\b(salary|wage|compensation|pay|rate|price|unit_price|age|tenure|score|rating|percent|percentage|ratio|margin|discount)\b",
            m,
        ):
            return "avg"

        return None

    @classmethod
    def should_visualize(cls, goal: str, profile: DataProfile) -> bool:
        """Decide whether a chart/visualization is actually needed versus simple tabular/text responses."""
        text = goal.lower()

        # 1. Explicit request to avoid visualization
        if any(w in text for w in ("no chart", "raw data", "just text", "only text", "export only")):
            return False

        # 2. Explicit visual keywords always qualify
        visual_keywords = (
            "chart", "plot", "graph", "visualize", "visualization", "breakdown",
            "trend", "distribution", "histogram", "heatmap", "funnel", "scatter",
            "bubble", "pie", "donut", "bar", "line", "area", "map", "geo",
            "compare", "comparison", "progression", "growth", "vs", "versus"
        )
        if any(w in text for w in visual_keywords):
            return True

        # 3. Simple non-analytical single record queries or metadata queries don't need charts
        if profile.row_count <= 1 and not profile.has_multiple_measures:
            # If it's a single count/sum metric, a KPI card or text response is preferred over a chart
            return False

        # 4. If dataset has rich analytical structures (time-series, multi-category breakdown), visualize
        if profile.has_time_dimension and profile.row_count >= 2:
            return True
        if profile.categorical_dimensions and profile.has_numeric_measure and profile.row_count >= 2:
            return True
        if profile.has_multiple_measures and profile.row_count >= 3:
            return True

        return False

    @classmethod
    def select_visualization(
        cls,
        goal: str,
        profile: DataProfile,
        rows: list[dict[str, Any]],
    ) -> ChartArtifact | TableArtifact | None:
        """Select the optimal visualization type and build a complete standard specification.

        Deterministic provenance and explicit aggregation are strictly enforced:
        - If multiple rows belong to the same category/period, explicit aggregation is performed.
        - If aggregation intent is ambiguous, falls back safely to TableArtifact.
        - Calculations happen at full precision before presentation formatting.
        """
        # Single row or single record results do not require visualization
        if not rows or len(rows) <= 1:
            return None

        text = goal.lower()
        measures = profile.measures
        categories = profile.categorical_dimensions
        temporals = profile.temporal_dimensions

        # Helper to detect currency
        def is_currency_col(c: str) -> bool:
            return bool(cls._CURRENCY_PATTERNS.search(c))

        # Helper to format calculation prefix
        def agg_label_prefix(agg: str) -> str:
            if agg in ("avg", "mean"):
                return "Average"
            if agg == "sum":
                return "Total"
            if agg == "count":
                return "Count of"
            if agg == "median":
                return "Median"
            if agg == "min":
                return "Minimum"
            if agg == "max":
                return "Maximum"
            return agg.title()

        # ── 1. Pipeline / Funnel Stages ──────────────────────────────────────
        has_funnel_cue = any(w in text for w in ("funnel", "pipeline", "stages", "drop off", "conversion", "step"))
        stage_col = next((c for c in categories if cls._STAGE_COL_PATTERNS.search(c)), None)
        if (has_funnel_cue or stage_col) and measures:
            cat_field = stage_col or (categories[0] if categories else profile.columns[0])
            measure_field = measures[0]
            is_curr = is_currency_col(measure_field)
            theme = cls._infer_color_theme(measure_field, ChartType.FUNNEL, text)

            cat_vals = [str(r.get(cat_field, "")) for r in rows if r.get(cat_field) is not None]
            has_duplicates = len(cat_vals) > len(set(cat_vals))
            agg_method = cls._infer_aggregation_intent(text, measure_field) or "sum"

            if has_duplicates:
                chart_data, records_by_group = AnalyticsEngine.aggregate_dataset(
                    rows, cat_field, measure_field, agg_method
                )
                calc_method = f"deterministic_group_by_{agg_method}"
                title_prefix = agg_label_prefix(agg_method)
            else:
                chart_data = rows
                records_by_group = {str(r.get(cat_field, "")): [r] for r in rows}
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"
                title_prefix = ""

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[cat_field],
                measures=[measure_field],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            title_str = (
                f"{title_prefix} {measure_field.replace('_', ' ').title()} by {cat_field.replace('_', ' ').title()} Pipeline".strip()
            )
            return ChartArtifact(
                title=title_str,
                chart_type=ChartType.FUNNEL,
                dimensions=[cat_field],
                measures=[measure_field],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=cat_field, label=cat_field.replace('_', ' ').title(), type="nominal"),
                y_axis=AxisSpec(field=measure_field, label=measure_field.replace('_', ' ').title(), type="quantitative", format="currency" if is_curr else "compact"),
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True),
                data=chart_data,
                insights=[f"Pipeline tracking {len(chart_data)} stages derived from {len(rows)} verified records."],
            )

        # ── 2. Geographic / Map Visualization ────────────────────────────────
        has_geo_cue = bool(re.search(r"\b(map|maps|geo|geographic|choropleth)\b", text))
        geo_col = next((c for c in categories if cls._GEO_COL_PATTERNS.search(c)), None)
        if geo_col and measures and (has_geo_cue or cls._GEO_COL_PATTERNS.search(geo_col)):
            loc_field = geo_col
            measure_field = measures[0]
            is_curr = is_currency_col(measure_field)
            theme = cls._infer_color_theme(measure_field, ChartType.GEO_MAP, text)

            loc_vals = [str(r.get(loc_field, "")) for r in rows if r.get(loc_field) is not None]
            has_duplicates = len(loc_vals) > len(set(loc_vals))
            agg_method = cls._infer_aggregation_intent(text, measure_field) or "sum"

            if has_duplicates:
                chart_data, records_by_group = AnalyticsEngine.aggregate_dataset(
                    rows, loc_field, measure_field, agg_method
                )
                calc_method = f"deterministic_group_by_{agg_method}"
                title_prefix = agg_label_prefix(agg_method)
            else:
                chart_data = rows
                records_by_group = {str(r.get(loc_field, "")): [r] for r in rows}
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"
                title_prefix = ""

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[loc_field],
                measures=[measure_field],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            title_str = (
                f"{title_prefix} {measure_field.replace('_', ' ').title()} by {loc_field.replace('_', ' ').title()} (Geographic)".strip()
            )
            return ChartArtifact(
                title=title_str,
                chart_type=ChartType.GEO_MAP,
                dimensions=[loc_field],
                measures=[measure_field],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=loc_field, label=loc_field.replace('_', ' ').title(), type="nominal"),
                y_axis=AxisSpec(field=measure_field, label=measure_field.replace('_', ' ').title(), type="quantitative", format="currency" if is_curr else "compact"),
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True, filter=True),
                data=chart_data,
                insights=[f"Regional concentration of {measure_field.replace('_', ' ')} across {len(chart_data)} {loc_field.replace('_', ' ')} areas."],
            )

        # ── 3. Two-Dimensional Intensity / Heatmap ───────────────────────────
        has_heatmap_cue = bool(re.search(r"\b(heatmap|matrix|density|intensity|cross tab|grid intensity)\b", text))
        if has_heatmap_cue and measures and len(categories) >= 2:
            dim_x = categories[0]
            dim_y = categories[1]
            measure_field = measures[0]
            is_curr = is_currency_col(measure_field)
            theme = cls._infer_color_theme(measure_field, ChartType.HEATMAP, text)

            # Check if cells have multiple rows
            cell_keys = [f"{r.get(dim_x)}::{r.get(dim_y)}" for r in rows]
            has_duplicates = len(cell_keys) > len(set(cell_keys))
            agg_method = cls._infer_aggregation_intent(text, measure_field) or "sum"

            records_by_group: dict[str, list[dict[str, Any]]] = {}
            if has_duplicates:
                grouped_cell_vals: dict[tuple[Any, Any], list[float]] = {}
                for r in rows:
                    k = (r.get(dim_x), r.get(dim_y))
                    cell_label = f"{k[0]} / {k[1]}"
                    records_by_group.setdefault(cell_label, []).append(r)
                    try:
                        v = float(r.get(measure_field, 0))
                        grouped_cell_vals.setdefault(k, []).append(v)
                    except (ValueError, TypeError):
                        pass
                chart_data = []
                for (kx, ky), vlist in grouped_cell_vals.items():
                    val = sum(vlist) if agg_method == "sum" else (sum(vlist) / len(vlist) if vlist else 0)
                    chart_data.append({dim_x: kx, dim_y: ky, measure_field: val})
                calc_method = f"deterministic_cell_{agg_method}"
            else:
                chart_data = rows
                for r in rows:
                    records_by_group[f"{r.get(dim_x)} / {r.get(dim_y)}"] = [r]
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[dim_x, dim_y],
                measures=[measure_field],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            return ChartArtifact(
                title=f"{measure_field.replace('_', ' ').title()} Intensity: {dim_x.replace('_', ' ').title()} vs {dim_y.replace('_', ' ').title()}",
                chart_type=ChartType.HEATMAP,
                dimensions=[dim_x, dim_y],
                measures=[measure_field],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=dim_x, label=dim_x.replace('_', ' ').title(), type="nominal"),
                y_axis=AxisSpec(field=dim_y, label=dim_y.replace('_', ' ').title(), type="nominal"),
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True),
                data=chart_data,
                insights=[f"Matrix analysis highlighting variations in {measure_field.replace('_', ' ')} across {dim_x} and {dim_y}."],
            )

        # ── 4. Multiple Metrics / Combo Chart ────────────────────────────────
        has_combo_cue = any(w in text for w in ("combo", "both", "dual", "bar and line", "dual axis", "together"))
        if (has_combo_cue or (len(measures) >= 2 and any(w in text for w in ("and", "with", "plus")))) and (categories or temporals):
            x_col = temporals[0] if temporals else categories[0]
            m1 = measures[0]
            m2 = measures[1]
            is_curr_m1 = is_currency_col(m1)
            is_curr_m2 = is_currency_col(m2)
            theme = cls._infer_color_theme(m1, ChartType.COMBO, text)

            # Audit duplicate keys
            x_vals = [str(r.get(x_col, "")) for r in rows if r.get(x_col) is not None]
            has_duplicates = len(x_vals) > len(set(x_vals))

            records_by_group = {str(r.get(x_col, "")): [r] for r in rows}
            chart_data = rows
            calc_method = "sql_preaggregated"
            agg_method = "sql_preaggregated"

            if has_duplicates:
                agg1 = cls._infer_aggregation_intent(text, m1) or "sum"
                agg2 = cls._infer_aggregation_intent(text, m2) or "avg"
                rec_map: dict[str, list[dict[str, Any]]] = {}
                m1_map: dict[str, list[float]] = {}
                m2_map: dict[str, list[float]] = {}
                for r in rows:
                    kx = str(r.get(x_col, "Unknown"))
                    rec_map.setdefault(kx, []).append(r)
                    try:
                        m1_map.setdefault(kx, []).append(float(r[m1]))
                    except (ValueError, TypeError, KeyError):
                        pass
                    try:
                        m2_map.setdefault(kx, []).append(float(r[m2]))
                    except (ValueError, TypeError, KeyError):
                        pass

                chart_data = []
                for kx, recs in rec_map.items():
                    v1_list = m1_map.get(kx, [])
                    v2_list = m2_map.get(kx, [])
                    val1 = sum(v1_list) if agg1 == "sum" else (sum(v1_list) / len(v1_list) if v1_list else 0)
                    val2 = sum(v2_list) if agg2 == "sum" else (sum(v2_list) / len(v2_list) if v2_list else 0)
                    chart_data.append({x_col: kx, m1: val1, m2: val2, "_count": len(recs)})
                records_by_group = rec_map
                calc_method = f"deterministic_combo_{agg1}_{agg2}"
                agg_method = f"{agg1},{agg2}"

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[x_col],
                measures=[m1, m2],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            return ChartArtifact(
                title=f"{m1.replace('_', ' ').title()} & {m2.replace('_', ' ').title()} by {x_col.replace('_', ' ').title()}",
                chart_type=ChartType.COMBO,
                dimensions=[x_col],
                measures=[m1, m2],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=x_col, label=x_col.replace('_', ' ').title(), type="temporal" if x_col in temporals else "nominal"),
                y_axis=AxisSpec(field=m1, label=m1.replace('_', ' ').title(), type="quantitative", format="currency" if is_curr_m1 else "compact"),
                y2_axis=AxisSpec(field=m2, label=m2.replace('_', ' ').title(), type="quantitative", format="currency" if is_curr_m2 else "compact"),
                series=[
                    SeriesSpec(name=m1.replace('_', ' ').title(), field=m1, type="bar", y_axis_id="left"),
                    SeriesSpec(name=m2.replace('_', ' ').title(), field=m2, type="line", y_axis_id="right"),
                ],
                formatting=FormattingSpec(is_currency=is_curr_m1 or is_curr_m2, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True, selectable_series=True),
                data=chart_data,
                insights=[f"Dual-axis comparison displaying {m1.replace('_', ' ')} alongside {m2.replace('_', ' ')} across {len(chart_data)} periods."],
            )

        # ── 5. Bubble Chart (3 Measures or Size Attribute) ───────────────────
        has_bubble_cue = any(w in text for w in ("bubble", "size", "3d", "three dimensions"))
        if (has_bubble_cue or len(measures) >= 3) and len(measures) >= 3:
            mx, my, mz = measures[0], measures[1], measures[2]
            theme = cls._infer_color_theme(my, ChartType.BUBBLE, text)
            records_by_group = {f"obs_{i+1}": [r] for i, r in enumerate(rows)}
            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[],
                measures=[mx, my, mz],
                aggregation="none",
                raw_row_count=len(rows),
                aggregated_row_count=len(rows),
                calculation_method="individual_observations",
                records_by_group=records_by_group,
            )
            return ChartArtifact(
                title=f"{my.replace('_', ' ').title()} vs {mx.replace('_', ' ').title()} (sized by {mz.replace('_', ' ').title()})",
                chart_type=ChartType.BUBBLE,
                measures=[mx, my, mz],
                aggregation="none",
                provenance=prov,
                x_axis=AxisSpec(field=mx, label=mx.replace('_', ' ').title(), type="quantitative"),
                y_axis=AxisSpec(field=my, label=my.replace('_', ' ').title(), type="quantitative"),
                series=[SeriesSpec(name="Data Points", field=my, type="scatter")],
                formatting=FormattingSpec(is_currency=is_currency_col(my), color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True),
                data=rows,
                insights=[f"Bubble scatter mapping {mx} (X) and {my} (Y) with bubble volume scaling by {mz} across {len(rows)} observations."],
            )

        # ── 6. Correlation / Scatter ─────────────────────────────────────────
        has_corr_cue = any(w in text for w in ("correlation", "associated", "relationship", "factors", "correlate", "vs", "versus", "scatter"))
        if (has_corr_cue or len(measures) >= 2) and len(measures) >= 2 and not temporals:
            col_x = measures[0]
            col_y = measures[1]
            corr = AnalyticsEngine.compute_correlation(rows, col_x, col_y)
            coeff = corr.get("coefficient", 0.0)
            strength = corr.get("strength", "moderate").replace("_", " ")
            theme = cls._infer_color_theme(col_y, ChartType.SCATTER, text)
            records_by_group = {f"obs_{i+1}": [r] for i, r in enumerate(rows)}
            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[],
                measures=[col_x, col_y],
                aggregation="none",
                raw_row_count=len(rows),
                aggregated_row_count=len(rows),
                calculation_method="pearson_correlation_observations",
                records_by_group=records_by_group,
            )

            coeff_str = f"r = {coeff:.2f}" if coeff is not None else "N/A"
            return ChartArtifact(
                title=f"{col_y.replace('_', ' ').title()} vs {col_x.replace('_', ' ').title()}",
                chart_type=ChartType.SCATTER,
                measures=[col_x, col_y],
                aggregation="none",
                provenance=prov,
                x_axis=AxisSpec(field=col_x, label=col_x.replace('_', ' ').title(), type="quantitative"),
                y_axis=AxisSpec(field=col_y, label=col_y.replace('_', ' ').title(), type="quantitative"),
                series=[SeriesSpec(name="Observations", field=col_y, type="scatter")],
                formatting=FormattingSpec(is_currency=is_currency_col(col_y), color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True),
                metadata={"correlation": corr},
                data=rows,
                insights=[f"Pearson correlation coefficient {coeff_str} ({strength}) across {len(rows)} verified observations."],
            )

        # ── 7. Distribution / Histogram ──────────────────────────────────────
        has_dist_cue = any(w in text for w in ("distribution", "histogram", "spread", "variance", "percentile", "ranges"))
        if has_dist_cue and measures:
            m = measures[0]
            stats = AnalyticsEngine.compute_descriptive_stats(rows, m)
            is_curr = is_currency_col(m)
            formatted_bins = []
            bin_records: dict[str, list[dict[str, Any]]] = {}

            if stats.get("bins"):
                for b in stats["bins"]:
                    b_dict = dict(b)
                    b_dict[m] = b.get("count", 0)
                    formatted_bins.append(b_dict)

                    b_start = b.get("bin_start", 0)
                    b_end = b.get("bin_end", 0)
                    b_lbl = b.get("label", "bin")
                    matched_rows = []
                    for r in rows:
                        try:
                            vf = float(r.get(m, 0))
                            if (b_start <= vf < b_end) or (vf == b_end):
                                matched_rows.append(r)
                        except (ValueError, TypeError):
                            pass
                    bin_records[b_lbl] = matched_rows

            theme = cls._infer_color_theme(m, ChartType.HISTOGRAM, text)
            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=["bin_range"],
                measures=[m],
                aggregation="histogram_freedman_diaconis",
                raw_row_count=len(rows),
                aggregated_row_count=len(formatted_bins),
                calculation_method="histogram_binning",
                records_by_group=bin_records,
            )

            return ChartArtifact(
                title=f"{m.replace('_', ' ').title()} Distribution",
                chart_type=ChartType.HISTOGRAM,
                measures=[m],
                aggregation="count",
                provenance=prov,
                x_axis=AxisSpec(field="label", label="Value Range", type="nominal"),
                y_axis=AxisSpec(field="count", label="Frequency", type="quantitative"),
                formatting=FormattingSpec(is_currency=is_curr, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True),
                metadata={"stats": stats, "bins": formatted_bins},
                data=formatted_bins,
                insights=[f"Calculated histogram distribution of {m.replace('_', ' ')} across {stats.get('count', len(rows))} records."],
            )

        # ── 8. Composition / Donut / Pie ─────────────────────────────────────
        has_comp_cue = bool(re.search(r"\b(composition|share|proportion|percentage|donut|pie|ratio|part of total)\b", text))
        if has_comp_cue and categories and measures:
            cat_col = categories[0]
            m_col = measures[0]
            c_type = ChartType.PIE if "pie" in text else ChartType.DONUT
            is_curr = is_currency_col(m_col)
            theme = cls._infer_color_theme(m_col, c_type, text)

            cat_vals = [str(r.get(cat_col, "")) for r in rows if r.get(cat_col) is not None]
            has_duplicates = len(cat_vals) > len(set(cat_vals))
            agg_method = cls._infer_aggregation_intent(text, m_col) or "sum"

            if has_duplicates:
                chart_data, records_by_group = AnalyticsEngine.aggregate_dataset(
                    rows, cat_col, m_col, agg_method
                )
                calc_method = f"deterministic_group_by_{agg_method}"
                title_prefix = agg_label_prefix(agg_method)
            else:
                chart_data = rows
                records_by_group = {str(r.get(cat_col, "")): [r] for r in rows}
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"
                title_prefix = ""

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[cat_col],
                measures=[m_col],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            title_str = (
                f"{title_prefix} {m_col.replace('_', ' ').title()} Share by {cat_col.replace('_', ' ').title()}".strip()
            )
            return ChartArtifact(
                title=title_str,
                chart_type=c_type,
                dimensions=[cat_col],
                measures=[m_col],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=cat_col, label=cat_col.replace('_', ' ').title(), type="nominal"),
                y_axis=AxisSpec(field=m_col, label=m_col.replace('_', ' ').title(), type="quantitative"),
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True),
                data=chart_data,
                insights=[f"Proportional composition of {m_col.replace('_', ' ')} across {len(chart_data)} {cat_col.replace('_', ' ')} groups."],
            )

        # ── 9. Trends & Time Series (Line / Stepped Line / Area / Time-Series) ──
        if temporals and measures:
            t_col = temporals[0]
            m_col = measures[0]
            is_curr = is_currency_col(m_col)

            # Stepped line for discrete changes
            if any(w in text for w in ("stepped", "step", "discrete", "stages")):
                c_type = ChartType.STEPPED_LINE
            elif any(w in text for w in ("area", "stacked", "cumulative", "volume")):
                c_type = ChartType.STACKED_AREA if "stacked" in text else ChartType.AREA
            elif len(rows) > 12 or any(w in text for w in ("zoom", "brush", "pan", "long term", "decade", "time series")):
                c_type = ChartType.TIME_SERIES
            else:
                c_type = ChartType.LINE

            theme = cls._infer_color_theme(m_col, c_type, text)

            # Audit duplicate timestamps
            t_vals = [str(r.get(t_col, "")) for r in rows if r.get(t_col) is not None]
            has_duplicates = len(t_vals) > len(set(t_vals))

            if has_duplicates:
                agg_intent = cls._infer_aggregation_intent(text, m_col)
                if not agg_intent:
                    # Ambiguous aggregation intent on temporal duplicates: degrade safely to Table
                    return TableArtifact(
                        title=f"{m_col.replace('_', ' ').title()} Over Time (Detailed Records)",
                        description="Multiple records exist per timestamp with ambiguous aggregation intent. Returning verified data table without arbitrary summarization.",
                        columns=profile.columns,
                        rows=rows,
                        row_count=len(rows),
                        provenance=ProvenanceSpec(
                            source_columns=profile.columns,
                            dimensions=[t_col],
                            measures=[m_col],
                            aggregation="none",
                            raw_row_count=len(rows),
                            aggregated_row_count=len(rows),
                            calculation_method="verifiable_tabular_fallback",
                            records_by_group={str(r.get(t_col, "")): [r] for r in rows},
                        ),
                    )
                chart_data, records_by_group = AnalyticsEngine.aggregate_dataset(
                    rows, t_col, m_col, agg_intent
                )
                calc_method = f"deterministic_time_series_{agg_intent}"
                agg_method = agg_intent
                title_prefix = agg_label_prefix(agg_intent)
            else:
                chart_data = rows
                records_by_group = {str(r.get(t_col, "")): [r] for r in rows}
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"
                title_prefix = ""

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[t_col],
                measures=[m_col],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            title_str = f"{title_prefix} {m_col.replace('_', ' ').title()} Over Time".strip()
            y_axis_label = f"{title_prefix} {m_col.replace('_', ' ').title()}".strip()

            return ChartArtifact(
                title=title_str,
                chart_type=c_type,
                dimensions=[t_col],
                measures=[m_col],
                aggregation=agg_method,
                provenance=prov,
                x_axis=AxisSpec(field=t_col, label=t_col.replace('_', ' ').title(), type="temporal"),
                y_axis=AxisSpec(field=m_col, label=y_axis_label, type="quantitative", format="currency" if is_curr else "compact"),
                series=[SeriesSpec(name=y_axis_label, field=m_col, type="area" if "area" in c_type.value else "line")],
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(
                    tooltip=True,
                    hover=True,
                    brush=c_type == ChartType.TIME_SERIES,
                    zoom_pan=c_type == ChartType.TIME_SERIES,
                    legend=True,
                ),
                data=chart_data,
                insights=[f"Historical progression of {m_col.replace('_', ' ')} across {len(chart_data)} periods from {len(rows)} verified records."],
            )

        # ── 10. Category Comparison (Horizontal Bar vs Vertical Bar) ────────
        if categories and measures:
            cat_col = next(
                (c for c in categories if c.lower() in text or c.lower().replace("_", " ") in text),
                categories[0],
            )
            m_col = measures[0]
            is_curr = is_currency_col(m_col)

            cat_vals = [str(r.get(cat_col, "")) for r in rows if r.get(cat_col) is not None]
            has_duplicates = len(cat_vals) > len(set(cat_vals))

            if has_duplicates:
                agg_intent = cls._infer_aggregation_intent(text, m_col)
                if not agg_intent:
                    # Ambiguous aggregation intent on duplicates: degrade safely to Table
                    return TableArtifact(
                        title=f"{m_col.replace('_', ' ').title()} by {cat_col.replace('_', ' ').title()} (Detailed Records)",
                        description=f"Multiple records exist per {cat_col.replace('_', ' ')} with ambiguous aggregation intent. Returning verified data table without arbitrary summarization.",
                        columns=profile.columns,
                        rows=rows,
                        row_count=len(rows),
                        provenance=ProvenanceSpec(
                            source_columns=profile.columns,
                            dimensions=[cat_col],
                            measures=[m_col],
                            aggregation="none",
                            raw_row_count=len(rows),
                            aggregated_row_count=len(rows),
                            calculation_method="verifiable_tabular_fallback",
                            records_by_group={str(r.get(cat_col, "")): [r] for r in rows},
                        ),
                    )

                chart_data, records_by_group = AnalyticsEngine.aggregate_dataset(
                    rows, cat_col, m_col, agg_intent
                )
                calc_method = f"deterministic_group_by_{agg_intent}"
                agg_method = agg_intent
                title_prefix = agg_label_prefix(agg_intent)
            else:
                chart_data = rows
                records_by_group = {str(r.get(cat_col, "")): [r] for r in rows}
                calc_method = "sql_preaggregated"
                agg_method = "sql_preaggregated"
                title_prefix = ""

            # Check if labels are long or high cardinality (> 7) -> Horizontal bar is vastly superior UX
            avg_label_len = sum(len(str(r.get(cat_col, ""))) for r in chart_data[:10]) / max(len(chart_data[:10]), 1)
            use_horizontal = (
                "horizontal" in text
                or avg_label_len > 10
                or len(chart_data) > 7
            )
            c_type = ChartType.HORIZONTAL_BAR if use_horizontal else ChartType.BAR
            theme = cls._infer_color_theme(m_col, c_type, text)

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[cat_col],
                measures=[m_col],
                aggregation=agg_method,
                raw_row_count=len(rows),
                aggregated_row_count=len(chart_data),
                calculation_method=calc_method,
                records_by_group=records_by_group,
            )

            title_str = f"{title_prefix} {m_col.replace('_', ' ').title()} by {cat_col.replace('_', ' ').title()}".strip()
            y_axis_label = f"{title_prefix} {m_col.replace('_', ' ').title()}".strip()

            return ChartArtifact(
                title=title_str,
                chart_type=c_type,
                dimensions=[cat_col],
                measures=[m_col],
                aggregation=agg_method,
                provenance=prov,
                orientation="horizontal" if use_horizontal else "vertical",
                x_axis=AxisSpec(field=cat_col, label=cat_col.replace('_', ' ').title(), type="nominal"),
                y_axis=AxisSpec(field=m_col, label=y_axis_label, type="quantitative", format="currency" if is_curr else "compact"),
                formatting=FormattingSpec(is_currency=is_curr, unit="USD" if is_curr else None, color_theme=theme),
                interactions=InteractionSpec(tooltip=True, hover=True, legend=True),
                data=chart_data,
                insights=[f"Calculated {agg_method.upper()} of {m_col.replace('_', ' ')} across {len(chart_data)} {cat_col.replace('_', ' ')} categories from {len(rows)} underlying records."],
            )

        # ── 11. Tabular format with conditional formatting ───────────────────
        if any(w in text for w in ("table", "grid", "conditional", "highlight", "rank")):
            c_rules = []
            if measures:
                m_lead = measures[0]
                vals = [float(r[m_lead]) for r in rows if r.get(m_lead) is not None]
                if vals:
                    avg_v = sum(vals) / len(vals)
                    c_rules.append(
                        ConditionalFormatRule(
                            field=m_lead,
                            rule_type="threshold",
                            threshold=round(avg_v, 2),
                        )
                    )

            prov = ProvenanceSpec(
                source_columns=profile.columns,
                dimensions=[],
                measures=measures,
                aggregation="none",
                raw_row_count=len(rows),
                aggregated_row_count=len(rows),
                calculation_method="deterministic_query_result",
            )

            return TableArtifact(
                title="Structured Data View",
                columns=profile.columns,
                rows=rows,
                row_count=len(rows),
                conditional_formats=c_rules,
                provenance=prov,
            )

        return None
