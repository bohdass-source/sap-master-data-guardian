/** Mirror of backend/app/schemas/*.py and backend/app/domain/{enums,permissions}.py. */

export type Uuid = string;
/** ISO 8601 date without time, e.g. 2026-01-01. */
export type IsoDate = string;
/** ISO 8601 timestamp with offset. */
export type IsoDateTime = string;
export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };
export type JsonObject = { [key: string]: JsonValue };

// --- enums -----------------------------------------------------------------

export const ENTITY_TYPES = [
  "business_partners",
  "contract_accounts",
  "connection_objects",
  "premises",
  "installations",
  "contracts",
  "device_locations",
  "devices",
  "points_of_delivery",
  "market_locations",
  "metering_locations",
  "location_assignments",
  "pod_assignments",
] as const;
export type EntityType = (typeof ENTITY_TYPES)[number];

export const SEVERITIES = ["critical", "high", "medium", "low"] as const;
export type Severity = (typeof SEVERITIES)[number];

export const RULE_CATEGORIES = [
  "completeness",
  "uniqueness",
  "validity",
  "consistency",
  "referential_integrity",
  "timeliness",
  "migration_readiness",
] as const;
export type RuleCategory = (typeof RULE_CATEGORIES)[number];

export const ROLES = ["admin", "sap_consultant", "data_steward", "reviewer", "auditor", "employee"] as const;
export type Role = (typeof ROLES)[number];

export type ImportStatus = "staged" | "invalid" | "committed" | "discarded";
export type ImportSource = "upload" | "synthetic" | "mock_sap" | "s4hana";
export type RowStatus = "valid" | "rejected";
export type SnapshotKind = "import" | "corrected";
export type RunStatus = "queued" | "running" | "completed" | "failed";

export const ISSUE_STATUSES = [
  "open",
  "in_review",
  "approved",
  "resolved",
  "rejected",
  "false_positive",
  "waived",
] as const;
export type IssueStatus = (typeof ISSUE_STATUSES)[number];

export const DUPLICATE_STATUSES = [
  "new",
  "in_review",
  "confirmed_duplicate",
  "not_duplicate",
  "resolved",
] as const;
export type DuplicateStatus = (typeof DUPLICATE_STATUSES)[number];

export type MatchMethod = "exact" | "normalized" | "fuzzy" | "semantic";
export const PROPOSAL_STATUSES = ["proposed", "approved", "rejected", "applied"] as const;
export type ProposalStatus = (typeof PROPOSAL_STATUSES)[number];
export type ReadinessStatus =
  | "not_assessed"
  | "assessment_in_progress"
  | "requires_remediation"
  | "ready_for_technical_review";

export const MAPPING_STATUSES = [
  "unmapped",
  "mapped",
  "validated",
  "requires_sap_consultant_review",
] as const;
export type MappingStatus = (typeof MAPPING_STATUSES)[number];

export const REPORT_TYPES = ["data_quality_report", "issues_report", "mapping_report", "data_export"] as const;
export type ReportType = (typeof REPORT_TYPES)[number];
export const REPORT_FORMATS = ["csv", "xlsx", "json", "html"] as const;
export type ReportFormat = (typeof REPORT_FORMATS)[number];
export type AIProvider = "offline" | "ollama" | "openai";

export type Permission =
  | "dataset:read"
  | "dataset:import"
  | "dataset:delete"
  | "pii:read"
  | "dataset:read_all"
  | "assessment:run"
  | "issue:edit"
  | "issue:decide"
  | "correction:propose"
  | "correction:apply"
  | "duplicate:review"
  | "profile:edit"
  | "mapping:edit"
  | "rule:edit"
  | "report:read"
  | "report:generate"
  | "ai:use"
  | "audit:read"
  | "user:manage";

// --- common ----------------------------------------------------------------

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type SortOrder = "asc" | "desc";

export interface ErrorBody {
  code: string;
  message: string;
  details: JsonValue;
  request_id: string | null;
}

export interface UserRef {
  id: Uuid;
  display_name: string;
}

export interface TimelineEntry {
  id: number;
  created_at: IsoDateTime;
  actor_name: string;
  action: string;
  action_label: string;
  object_type: string;
  object_id: string | null;
  dataset_id: Uuid | null;
  details: JsonObject;
  object_name: string | null;
  /** Also for deleted data sets, until they are purged. */
  dataset_name: string | null;
  /** Display names of the user ids in `details`. */
  people: Record<Uuid, string>;
}

// --- identity --------------------------------------------------------------

export interface LoginRequest {
  username: string;
  password: string;
}

export interface SessionInfo {
  id: Uuid;
  username: string;
  display_name: string;
  role: Role;
  permissions: Permission[];
  is_demo: boolean;
  csrf_token: string;
  expires_at: IsoDateTime;
}

export interface UserOut {
  id: Uuid;
  username: string;
  display_name: string;
  role: Role;
  is_active: boolean;
  is_demo: boolean;
  created_at: IsoDateTime;
}

export interface UserCreate {
  username: string;
  display_name: string;
  role: Role;
  password: string;
}

export interface UserUpdate {
  display_name?: string;
  role?: Role;
  is_active?: boolean;
  password?: string;
}

// --- datasets and imports --------------------------------------------------

export interface CatalogField {
  name: string;
  label: string;
  type: "string" | "date" | "integer" | "enum";
  is_key: boolean;
  max_length: number;
  reference: EntityType | null;
  enum_values: string[];
  pii: boolean;
}

export interface CatalogEntity {
  type: EntityType;
  label: string;
  label_plural: string;
  origin: "sap_concept" | "german_market_concept" | "application_mapping";
  key: string;
  fields: CatalogField[];
}

export interface SnapshotOut {
  id: Uuid;
  version: number;
  kind: SnapshotKind;
  parent_id: Uuid | null;
  label: string;
  record_counts: Partial<Record<EntityType, number>>;
  total_records: number;
  created_at: IsoDateTime;
  created_by: UserRef | null;
  latest_run_id: Uuid | null;
  latest_score: number | null;
  readiness_status: ReadinessStatus;
}

export interface DatasetOut {
  id: Uuid;
  name: string;
  description: string;
  owner: UserRef;
  is_synthetic: boolean;
  created_at: IsoDateTime;
  latest_snapshot: SnapshotOut | null;
}

export interface DatasetDetail extends DatasetOut {
  snapshots: SnapshotOut[];
  shared_with: UserRef[];
  can_share: boolean;
}

export type MasterRecord = Record<string, string | number | null>;

export interface RecordsPage extends Page<MasterRecord> {
  entity_type: EntityType;
  masked_fields: string[];
}

export interface FileIssue {
  code: string;
  message_de: string;
}

export interface RowError {
  field: string | null;
  code: string;
  message_de: string;
}

export interface ImportFileOut {
  id: Uuid;
  position: number;
  filename: string;
  file_format: string;
  size_bytes: number;
  entity_type: EntityType | null;
  source_columns: string[];
  column_mapping: Record<string, string | null>;
  unmapped_columns: string[];
  file_errors: FileIssue[];
  row_count: number;
  valid_count: number;
  rejected_count: number;
}

export interface ImportJobOut {
  id: Uuid;
  dataset_id: Uuid;
  dataset_name: string;
  snapshot_id: Uuid | null;
  snapshot_version: number | null;
  source: ImportSource;
  status: ImportStatus;
  created_at: IsoDateTime;
  finished_at: IsoDateTime | null;
  created_by: UserRef;
  files: ImportFileOut[];
  row_count: number;
  valid_count: number;
  rejected_count: number;
}

export interface SourceRowOut {
  row_number: number;
  status: RowStatus;
  raw: JsonObject;
  normalized: JsonObject | null;
  errors: RowError[];
}

export interface MappingUpdate {
  entity_type: EntityType;
  column_mapping: Record<string, string | null>;
}

export interface CommitRequest {
  accept_rejected: boolean;
  label: string;
}

export type AdapterSource = "synthetic_clean" | "synthetic_corrupted" | "mock_sap" | "s4hana";

export interface AdapterImportRequest {
  source: AdapterSource;
  dataset_id?: Uuid;
  dataset_name?: string;
}

export interface ImportSourceInfo {
  source: AdapterSource;
  label: string;
  description: string;
  available: boolean;
  reason: string | null;
}

// --- assessments and readiness ---------------------------------------------

export interface EntityMetrics {
  entity_type: EntityType;
  total_records: number;
  valid_records: number;
  invalid_records: number;
  duplicate_candidates: number;
  reference_violations: number;
  blocking_issues: number;
  warnings: number;
  completeness_percent: number | null;
}

export interface RuleMetrics {
  rule_code: string;
  name_de: string;
  category: RuleCategory;
  severity: Severity;
  checked_records: number;
  findings: number;
  affected_records: number;
}

export interface RunMetrics {
  total_records: number;
  valid_records: number;
  invalid_records: number;
  duplicate_candidates: number;
  reference_violations: number;
  blocking_issues: number;
  warnings: number;
  completeness_percent: number | null;
  issues_total: number;
  issues_by_severity: Partial<Record<Severity, number>>;
  issues_by_category: Partial<Record<RuleCategory, number>>;
  entities: EntityMetrics[];
  rules: RuleMetrics[];
  notes: string[];
  duration_ms: number;
}

export interface ScoreComponent {
  key: string;
  label_de: string;
  weight: number;
  value: number | null;
  contribution: number;
  affected: number;
  checked: number;
  explanation_de: string;
}

export interface ReadinessReason {
  code: string;
  blocking: boolean;
  message_de: string;
}

export interface ReadinessResult {
  status: ReadinessStatus;
  score: number | null;
  formula_de: string;
  components: ScoreComponent[];
  reasons: ReadinessReason[];
  missing_entities: EntityType[];
  open_blocking_issues: number;
}

export interface AssessmentCreate {
  snapshot_id: Uuid;
  profile_id: Uuid;
  as_of_date?: IsoDate;
}

export interface AssessmentOut {
  id: Uuid;
  dataset_id: Uuid;
  dataset_name: string;
  snapshot_id: Uuid;
  snapshot_version: number;
  profile_id: Uuid;
  profile_code: string;
  profile_name: string;
  as_of_date: IsoDate;
  status: RunStatus;
  error_message: string | null;
  created_at: IsoDateTime;
  started_at: IsoDateTime | null;
  finished_at: IsoDateTime | null;
  requested_by: UserRef | null;
  score: number | null;
  readiness_status: ReadinessStatus;
  issues_total: number | null;
  blocking_issues: number | null;
}

export interface AssessmentDetail extends AssessmentOut {
  metrics: RunMetrics | null;
  readiness: ReadinessResult | null;
}

export interface ReviewProgress {
  issues_total: number;
  issues_open: number;
  issues_decided: number;
  duplicates_total: number;
  duplicates_open: number;
}

export interface ReadinessOverview {
  assessment: AssessmentOut | null;
  metrics: RunMetrics | null;
  at_assessment: ReadinessResult | null;
  after_review: ReadinessResult | null;
  review: ReviewProgress | null;
  status: ReadinessStatus;
  disclaimer_de: string;
}

export interface TrendPoint {
  run_id: Uuid;
  snapshot_id: Uuid;
  snapshot_version: number;
  finished_at: IsoDateTime;
  score: number | null;
  issues_total: number;
  blocking_issues: number;
  completeness_percent: number | null;
}

export interface DashboardOut {
  dataset_id: Uuid | null;
  assessment: AssessmentOut | null;
  metrics: RunMetrics | null;
  readiness: ReadinessResult | null;
  review: ReviewProgress | null;
  critical_issues: number | null;
  trend: TrendPoint[];
}

// --- issues and duplicates -------------------------------------------------

export interface IssueOut {
  id: Uuid;
  run_id: Uuid;
  dataset_id: Uuid;
  snapshot_id: Uuid;
  snapshot_version: number;
  rule_code: string;
  rule_name: string;
  category: RuleCategory;
  entity_type: EntityType;
  entity_id: string;
  field: string | null;
  severity: Severity;
  blocking: boolean;
  status: IssueStatus;
  description: string;
  proposed_action: string;
  assigned_to: UserRef | null;
  created_at: IsoDateTime;
  reviewed_at: IsoDateTime | null;
  resolved_at: IsoDateTime | null;
}

export interface CommentOut {
  id: Uuid;
  author: UserRef;
  body: string;
  created_at: IsoDateTime;
}

export interface DecisionOut {
  id: Uuid;
  from_status: string;
  to_status: string;
  comment: string;
  decided_by: UserRef;
  created_at: IsoDateTime;
}

export interface ProposalOut {
  id: Uuid;
  /** Null for a change of a record without a finding. */
  issue_id: Uuid | null;
  snapshot_id: Uuid;
  snapshot_version: number;
  entity_type: EntityType;
  entity_id: string;
  field: string;
  old_value: string | null;
  new_value: string | null;
  reason: string;
  status: ProposalStatus;
  proposed_by: UserRef;
  created_at: IsoDateTime;
  applied_snapshot_id: Uuid | null;
  can_decide: boolean;
  can_approve: boolean;
  can_revoke: boolean;
}

export interface PreviousDecision {
  issue_id: Uuid;
  snapshot_version: number;
  status: IssueStatus;
  reviewed_at: IsoDateTime | null;
}

export interface IssueDetail extends IssueOut {
  latest_snapshot_version: number;
  evidence: JsonObject;
  rule_version: number;
  rule_configuration: JsonObject;
  remediation_guidance: string;
  record: MasterRecord | null;
  comments: CommentOut[];
  decisions: DecisionOut[];
  proposals: ProposalOut[];
  timeline: TimelineEntry[];
  allowed_transitions: IssueStatus[];
  /** Who can be assigned; empty if the caller may not assign. */
  assignees: UserRef[];
  previous_decision: PreviousDecision | null;
}

export interface ProposalCreate {
  field: string;
  new_value: string | null;
  reason: string;
}

export interface RecordChangeCreate extends ProposalCreate {
  snapshot_id: Uuid;
  entity_type: EntityType;
  entity_id: string;
}

export interface ProposalDecision {
  decision: "approved" | "rejected";
  comment: string;
}

export interface ApplyResult {
  snapshot_id: Uuid;
  snapshot_version: number;
  applied: number;
}

export interface MatchComponent {
  field: string;
  label_de: string;
  value_a: string | null;
  value_b: string | null;
  similarity: number | null;
  matched: boolean;
}

export interface DuplicateOut {
  id: Uuid;
  run_id: Uuid;
  dataset_id: Uuid;
  entity_type: EntityType;
  key_a: string;
  key_b: string;
  label_a: string;
  label_b: string;
  score: number;
  method: MatchMethod;
  matching_fields: string[];
  status: DuplicateStatus;
  created_at: IsoDateTime;
  reviewed_at: IsoDateTime | null;
}

export interface DuplicateDetail extends DuplicateOut {
  components: MatchComponent[];
  record_a: MasterRecord;
  record_b: MasterRecord;
  blocking_keys: string[];
  decisions: DecisionOut[];
  allowed_transitions: DuplicateStatus[];
  notice_de: string;
}

// --- profiles and rules ----------------------------------------------------

export interface ScoreWeights {
  completeness: number;
  validity: number;
  referential_integrity: number;
  uniqueness: number;
  other: number;
}

export interface RuleThreshold {
  max_findings: number | null;
  max_percent: number | null;
}

export interface ProfileConfig {
  required_entities: EntityType[];
  required_fields: Partial<Record<EntityType, string[]>>;
  blocking_rules: string[];
  blocking_severities: Severity[];
  warning_rules: string[];
  rule_thresholds: Record<string, RuleThreshold>;
  max_reference_violation_percent: number | null;
  max_record_age_days: number | null;
  minimum_score: number;
  weights: ScoreWeights;
}

export interface ProfileOut {
  id: Uuid;
  code: string;
  name_de: string;
  description_de: string;
  configuration: ProfileConfig;
  is_builtin: boolean;
  updated_at: IsoDateTime | null;
}

export interface ProfileCreate {
  code: string;
  name_de: string;
  description_de: string;
  configuration: ProfileConfig;
}

export type ProfileUpdate = Partial<Omit<ProfileCreate, "code">>;

export interface RuleOut {
  id: Uuid;
  rule_code: string;
  name_de: string;
  description_de: string;
  entity_types: EntityType[];
  category: RuleCategory;
  severity: Severity;
  enabled: boolean;
  configuration: JsonObject;
  default_configuration: JsonObject;
  rule_version: number;
  remediation_guidance: string;
}

export interface RuleUpdate {
  enabled?: boolean;
  severity?: Severity;
  configuration?: JsonObject;
}

export interface RuleVersionOut {
  version: number;
  severity: Severity;
  configuration: JsonObject;
  created_at: IsoDateTime;
}

// --- reports and mappings --------------------------------------------------

export interface ReportRequest {
  report_type: ReportType;
  report_format: ReportFormat;
  run_id?: Uuid;
  snapshot_id?: Uuid;
  mapping_profile_id?: Uuid;
  entity_types?: EntityType[];
  only_open?: boolean;
  include_pii?: boolean;
}

export interface ReportOut {
  id: Uuid;
  dataset_id: Uuid;
  dataset_name: string;
  snapshot_version: number;
  run_id: Uuid | null;
  report_type: ReportType;
  report_format: ReportFormat;
  filename: string;
  size_bytes: number;
  sha256: string;
  parameters: JsonObject;
  created_at: IsoDateTime;
  created_by: UserRef;
}

export interface MappingEntry {
  entity_type: EntityType;
  source_field: string;
  target_object: string;
  target_field: string;
  transformation: string;
  status: MappingStatus;
  note: string;
}

export interface MappingProfileOut {
  id: Uuid;
  code: string;
  name_de: string;
  description_de: string;
  entries: MappingEntry[];
  status_counts: Partial<Record<MappingStatus, number>>;
  updated_at: IsoDateTime | null;
}

// --- assistant -------------------------------------------------------------

export interface Fact {
  id: string;
  label: string;
  value: string;
  source: string;
}

export interface GenerationMeta {
  generation_id: Uuid;
  provider: AIProvider;
  provider_label: string;
  is_language_model: boolean;
  model: string;
  fallback_reason: string | null;
  masked_fields: string[];
  question_answered: boolean;
  created_at: IsoDateTime;
}

interface Generated<T> {
  result: T;
  facts: Fact[];
  meta: GenerationMeta;
}

export type ExplainIssueResponse = Generated<{
  summary: string;
  migration_impact: string;
  dependencies: string[];
  recommended_steps: string[];
  cited_facts: string[];
  limitations: string;
}>;

export type SummarizeResponse = Generated<{
  summary: string;
  key_findings: string[];
  next_steps: string[];
  cited_facts: string[];
}>;

export type TicketDraftResponse = Generated<{
  title: string;
  description: string;
  acceptance_criteria: string[];
  cited_facts: string[];
}>;

export interface PriorityItem {
  rank: number;
  rule_code: string;
  rule_name: string;
  findings: number;
  blocking: number;
  dependent_records: number;
  priority_score: number;
  reason_de: string;
}

export interface PrioritiesOut {
  run_id: Uuid;
  method_de: string;
  items: PriorityItem[];
}

export interface AIStatus {
  configured_provider: AIProvider;
  active_provider: AIProvider;
  provider_label: string;
  model: string;
  external_data_transfer: boolean;
  status: "ready" | "unavailable" | "blocked_by_configuration";
  message_de: string;
}
