/**
 * Canonical Analytics Response Contract (analytics.v1)
 *
 * Defines TypeScript interfaces for analytical datasets, composable artifacts,
 * visual encodings, predictions, and evidence-backed insights.
 */

export type AnalyticsStatus = 'success' | 'partial' | 'fallback' | 'error';

export type ArtifactType =
  | 'kpi'
  | 'chart'
  | 'table'
  | 'forecast'
  | 'anomaly'
  | 'recommendation'
  | 'export';

export type ChartType =
  | 'line'
  | 'stepped_line'
  | 'bar'
  | 'horizontal_bar'
  | 'area'
  | 'stacked_area'
  | 'scatter'
  | 'bubble'
  | 'histogram'
  | 'heatmap'
  | 'box_plot'
  | 'pie'
  | 'donut'
  | 'combo'
  | 'funnel'
  | 'time_series'
  | 'geo_map'
  | 'table';

export type EncodingDataType = 'quantitative' | 'nominal' | 'ordinal' | 'temporal';

export type InsightSeverity = 'info' | 'positive' | 'warning' | 'critical';

export interface DatasetPayload {
  columns: string[];
  dtypes?: Record<string, string>;
  rows: Record<string, any>[];
  row_count: number;
}

export interface AxisSpec {
  field: string;
  label?: string;
  type?: string;
  format?: string;
  scale?: string;
}

export interface SeriesSpec {
  name: string;
  field: string;
  type?: 'bar' | 'line' | 'area' | 'scatter' | string;
  y_axis_id?: 'left' | 'right' | string;
  color?: string;
  stack_id?: string;
}

export interface FilterSpec {
  field: string;
  operator?: string;
  value?: any;
}

export interface FormattingSpec {
  is_currency?: boolean;
  unit?: string;
  precision?: number;
  compact?: boolean;
  date_format?: string;
  color_theme?: string;
}

export interface InteractionSpec {
  tooltip?: boolean;
  hover?: boolean;
  zoom_pan?: boolean;
  brush?: boolean;
  legend?: boolean;
  filter?: boolean;
  drill_down?: boolean;
  selectable_series?: boolean;
}

export interface ConditionalFormatRule {
  field: string;
  rule_type?: 'threshold' | 'color_scale' | 'badge' | 'bar' | string;
  threshold?: number;
  min_color?: string;
  max_color?: string;
  status_map?: Record<string, string>;
}

export interface EncodingField {
  field: string;
  type: EncodingDataType;
  title?: string;
  aggregate?: string;
  format?: string;
}

export interface ChartEncoding {
  x: EncodingField;
  y: EncodingField;
  series?: EncodingField;
  color?: EncodingField;
  size?: EncodingField;
  category?: EncodingField;
  y2?: EncodingField;
}

export interface GracefulFallbackSpec {
  chart_type: 'table' | 'kpi' | 'raw';
  reason?: string;
}

export interface ProvenanceSpec {
  source_columns: string[];
  dimensions: string[];
  measures: string[];
  aggregation: string;
  raw_row_count: number;
  aggregated_row_count: number;
  calculation_method: string;
  filters_applied?: string[];
  records_by_group?: Record<string, Record<string, any>[]>;
}

export interface BaseArtifact {
  id: string;
  type: ArtifactType;
  title: string;
  description?: string;
  is_estimate?: boolean;
  metadata?: Record<string, any>;
}

export interface KPIDelta {
  value: number;
  direction: 'up' | 'down' | 'flat';
  comparison: string;
}

export interface KPIArtifact extends BaseArtifact {
  type: 'kpi';
  value: number | string;
  unit?: string;
  target?: number;
  delta?: KPIDelta;
}

export interface ChartArtifact extends BaseArtifact {
  type: 'chart';
  chart_type: ChartType;
  dataset_ref?: string;
  encoding?: ChartEncoding;
  fallback?: GracefulFallbackSpec;

  // Standard loosely-coupled visualization contract
  x_axis?: AxisSpec;
  y_axis?: AxisSpec;
  y2_axis?: AxisSpec;
  series?: SeriesSpec[];
  dimensions?: string[];
  measures?: string[];
  filters?: FilterSpec[];
  aggregation?: string;
  formatting?: FormattingSpec;
  interactions?: InteractionSpec;
  data?: Record<string, any>[];
  insights?: string[];
  orientation?: 'vertical' | 'horizontal';
  provenance?: ProvenanceSpec;
}

export interface TableArtifact extends BaseArtifact {
  type: 'table';
  columns: string[];
  rows: Record<string, any>[];
  row_count: number;
  sort_by?: string;
  sort_direction?: 'asc' | 'desc';
  conditional_formats?: ConditionalFormatRule[];
  provenance?: ProvenanceSpec;
}

export interface ForecastSeriesPoint {
  timestamp: string;
  status: 'observed' | 'predicted' | 'estimated' | 'projected';
  value: number;
  lower_bound?: number | null;
  upper_bound?: number | null;
}

export interface ForecastArtifact extends BaseArtifact {
  type: 'forecast';
  time_dimension: string;
  measure: string;
  horizon: number;
  confidence_level: number;
  model_method: string;
  training_period?: string[];
  series: ForecastSeriesPoint[];
  diagnostics?: Record<string, any>;
  fallback: GracefulFallbackSpec;
}

export interface AnomalyPoint {
  identifier: string | number;
  observed_value: number;
  expected_value?: number;
  severity: 'low' | 'medium' | 'high' | 'critical';
  z_score?: number;
  reason?: string;
}

export interface AnomalyArtifact extends BaseArtifact {
  type: 'anomaly';
  measure: string;
  dimension?: string;
  anomaly_count: number;
  anomalous_points: AnomalyPoint[];
  detection_method: string;
}

export interface RecommendationArtifact extends BaseArtifact {
  type: 'recommendation';
  text: string;
  priority: 'low' | 'medium' | 'high' | 'critical';
  suggested_action?: string;
}

export interface ExportArtifact extends BaseArtifact {
  type: 'export';
  format: 'csv' | 'excel';
  filename: string;
  row_count: number;
  download_url?: string;
  content_base64?: string;
}

export type Artifact =
  | KPIArtifact
  | ChartArtifact
  | TableArtifact
  | ForecastArtifact
  | AnomalyArtifact
  | RecommendationArtifact
  | ExportArtifact;

export interface InsightEvidence {
  metric: string;
  dimension?: string;
  period?: string[];
  values: any[];
  baseline?: any;
  target?: any;
  delta_percentage?: number;
  sample_size?: number;
}

export interface InsightPayload {
  id: string;
  type: 'insight';
  text: string;
  severity: InsightSeverity;
  confidence?: number;
  evidence: InsightEvidence;
}

export interface AnalyticsMetadata {
  skills_invoked: string[];
  tools_used: string[];
  sample_size: number;
  execution_time_ms: number;
  supported_chart_types: string[];
  capabilities: string[];
  warnings?: string[];
}

export interface AnalyticsResult {
  schema_version: 'analytics.v1';
  type: 'analytics_result';
  status: AnalyticsStatus;
  dataset: DatasetPayload;
  artifacts: Artifact[];
  insights: InsightPayload[];
  metadata: AnalyticsMetadata;
}
