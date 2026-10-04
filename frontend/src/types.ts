/**
 * Type definitions for Agentic Database Studio
 */

export interface Connection {
  id: string;
  name: string;
  database_type: string;
  host?: string;
  port?: number;
  database?: string;
  user?: string;
  status: 'pending' | 'active' | 'error';
  created_at: string;
  updated_at: string;
}

export interface ConnectionUpdate {
  name?: string;
}

export interface ConnectionCreate {
  name: string;
  database_type: string;
  host: string;
  port: number;
  database: string;
  user: string;
  password?: string;
  sslmode?: string;
}

export interface DatabaseProfile {
  database_name: string;
  database_type: string;
  database_version: string;
  server_version: string;
  driver_version: string;
  capabilities: string[];
  features: Record<string, any>;
  schema_fingerprint: string;
}

export interface SchemaColumn {
  name: string;
  data_type: string;
  nullable: boolean;
  is_primary_key?: boolean;
  description?: string;
}

export interface SchemaTable {
  name: string;
  schema?: string;
  columns: SchemaColumn[];
  primary_key?: string[];
  foreign_keys?: Array<{
    column: string;
    target_table: string;
    target_column: string;
  }>;
  description?: string;
}

export interface SchemaData {
  tables: SchemaTable[];
  metadata?: Record<string, any>;
}

export interface SchemaResponse {
  connection_id: string;
  schema_id: string;
  version: number;
  discovery_status: string;
  schema_data: SchemaData;
}

export interface TokenUsageDetail {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
}

export interface ModelCallUsage {
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
}

export interface InteractionTokenUsage {
  current_interaction: TokenUsageDetail;
  conversation_total: TokenUsageDetail;
  model_calls: ModelCallUsage[];
}

export interface ExecutionResult {
  execution_id?: string;
  status?: string;
  columns?: string[];
  rows?: Record<string, any>[];
  row_count?: number;
  rows_affected?: number;
  duration_ms?: number;
  has_more?: boolean;
  pagination?: {
    limit: number;
    count: number;
    has_more: boolean;
  };
  error?: string;
}

export interface SafetyReport {
  operation?: string;
  target_table?: string;
  affected_count?: number;
  dependent_records?: Record<string, number>;
  risk_assessment?: string;
  is_safe_to_proceed?: boolean;
  validation_errors?: string[];
}

export interface VerificationReport {
  verified?: boolean;
  status?: string;
  actual_affected?: number;
  diagnosis?: string;
}

import type { AnalyticsResult } from './types/analytics';
export * from './types/analytics';

export interface InteractionTechnicalDetails {
  execution_id?: string | null;
  sql?: string | null;
  intent?: string | null;
  execution_result?: ExecutionResult | null;
  approval_id?: string | null;
  approval_status?: string | null;
  safety_report?: SafetyReport | null;
  verification_report?: VerificationReport | null;
  token_usage?: InteractionTokenUsage | null;
  analytics_result?: AnalyticsResult | null;
  error?: string | null;
}

export interface InteractionResponse {
  connection_id: string;
  conversation_id: string;
  user_message: string;
  response: string;
  analytics_result?: AnalyticsResult | null;
  token_usage: InteractionTokenUsage;
  technical_details: InteractionTechnicalDetails;
}

export interface TableDataResponse {
  connection_id: string;
  table: string;
  columns: string[];
  rows: Record<string, any>[];
  limit: number;
  offset: number;
  total_count: number | null;
  has_more: boolean;
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  timestamp: string;
  analytics_result?: AnalyticsResult | null;
  token_usage?: InteractionTokenUsage;
  technical_details?: InteractionTechnicalDetails;
  isApprovalPrompt?: boolean;
  isExecuting?: boolean;
}

export interface BusinessEntitySemantics {
  table_name: string;
  business_term: string;
  description: string;
  role: string;
  key_metrics: string[];
}

export interface BusinessContext {
  connection_id: string;
  domain: string;
  domain_key: string;
  summary: string;
  entities: BusinessEntitySemantics[];
  processes: string[];
  kpis: string[];
  quick_prompts: string[];
}

export interface ConversationSummary {
  id: string;
  connection_id: string;
  summary: string;
  total_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  analytics_result?: AnalyticsResult | null;
  created_at: string;
}
