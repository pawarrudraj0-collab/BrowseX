export interface SourceRecord {
  source_id: string;
  task_id: string;
  url: string;
  canonical_url: string;
  title?: string | null;
  http_status?: number | null;
  first_visited_at: string;
  last_visited_at: string;
  visit_count: number;
  reliability_score: number;
  redirect_history: string[];
}

export interface EvidenceSnippet {
  snippet_id: string;
  source_id: string;
  task_id: string;
  verbatim_quote: string;
  context_before?: string | null;
  context_after?: string | null;
  char_offset?: number | null;
  extracted_at: string;
}

export type VerificationStatus = 'unverified' | 'verified' | 'rejected' | 'contradictory';

export interface ResearchFinding {
  finding_id: string;
  task_id: string;
  source_id: string;
  entity_name: string;
  field_name: string;
  value: string;
  confidence: number;
  evidence_snippet_id: string;
  verbatim_quote: string;
  verification_status: VerificationStatus;
  notes?: string | null;
  extracted_at: string;
}

export interface MissingData {
  missing_id: string;
  task_id: string;
  entity_name: string;
  field_name: string;
  reason: string;
  source_id?: string | null;
  reported_at: string;
}

export interface ContradictionRecord {
  contradiction_id: string;
  task_id: string;
  entity_name: string;
  field_name: string;
  finding_ids: string[];
  conflicting_values: string[];
  description: string;
  detected_at: string;
}

export interface ComparisonMatrixEntry {
  entity_name: string;
  fields: Record<string, string | null>;
  evidence_quotes: Record<string, string>;
  sources: string[];
  missing_fields: string[];
}

export type ReportCompletionStatus = 'complete' | 'partial' | 'inconclusive';

export interface ResearchReport {
  report_id: string;
  task_id: string;
  objective: string;
  topic: string;
  entities_compared: string[];
  comparison_matrix: ComparisonMatrixEntry[];
  sources: SourceRecord[];
  findings: ResearchFinding[];
  missing_data: MissingData[];
  contradictions: ContradictionRecord[];
  completion_status: ReportCompletionStatus;
  executive_summary: string;
  generated_at: string;
}

export interface ResearchReportResponse {
  task_id: string;
  report?: ResearchReport | null;
}

export interface SourcesResponse {
  task_id: string;
  total: number;
  sources: SourceRecord[];
}

export interface FindingsResponse {
  task_id: string;
  total: number;
  findings: ResearchFinding[];
}

export interface VerificationResult {
  verification_id: string;
  task_id: string;
  finding_id: string;
  passed: boolean;
  checks: Record<string, boolean>;
  reasons: string[];
  verified_at: string;
}

export interface VerificationSummaryResponse {
  task_id: string;
  total_verifications: number;
  verified_count: number;
  rejected_count: number;
  contradiction_count: number;
  verifications: VerificationResult[];
  contradictions: ContradictionRecord[];
}
