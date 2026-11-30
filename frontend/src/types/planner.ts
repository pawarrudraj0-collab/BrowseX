export interface PlannerStatusResponse {
  configured: boolean;
  model: string;
  ready: boolean;
  message: string;
  provider?: 'groq' | 'gemini';
}

export interface SelectableModelOption {
  provider: 'groq' | 'gemini';
  model: string;
  available: boolean;
}

export interface PlannerModelsResponse {
  provider: 'groq' | 'gemini';
  model: string;
  label: string;
  models: SelectableModelOption[];
}

export interface SetPlannerModelResponse {
  provider: 'groq' | 'gemini';
  model: string;
  label: string;
  available: boolean;
}

export interface ResearchCriteria {
  name: string;
  description: string;
  required: boolean;
  expected_data_type: string;
}

export interface ResearchSource {
  source_id: string;
  purpose: string;
  suggested_search_query: string;
}

export interface ResearchStep {
  step_id: string;
  description: string;
  source_id: string;
  expected_information: string;
  success_condition: string;
}

export interface VerificationRequirement {
  requirement: string;
  validation_method: string;
}

export interface ResearchPlan {
  plan_id: string;
  original_objective: string;
  objective_summary: string;
  topic: string;
  intent: string;
  target_source_count: number;
  criteria: ResearchCriteria[];
  sources: ResearchSource[];
  steps: ResearchStep[];
  verification_requirements: VerificationRequirement[];
  completion_conditions: string[];
  created_at: string;
}
