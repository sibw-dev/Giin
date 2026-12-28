export type NodeType =
  | 'party'
  | 'politician'
  | 'organization'
  | 'corp'
  | 'individual'
  | 'other_income'
  | 'other_expense';

export type EdgeType = 'income' | 'expense' | 'affiliation';

export type ThemeMode = 'dark' | 'light';

export interface MetaYear {
  fiscal_year: string;
  label: string;
  org_count: number;
  node_count: number;
  edge_count: number;
  total_income: number;
  total_expense: number;
}

export interface GraphNodeRow {
  fiscal_year: string;
  node_id: string;
  node_type: NodeType;
  label: string;
  party_name: string;
  color: string;
  x: number;
  y: number;
  size: number;
  total_in: number;
  total_out: number;
  total_volume: number;
  lod_tier: number;
  org_category: string;
  is_fund_management_org?: number;
  is_diet_member_related_org?: number;
  law_clause?: string;
  prefecture: string;
  occupation: string;
  diet_member_id: string;
  house: string;
  source_pdf_name: string;
  source_pdf_url: string;
  report_uid?: number;
  has_report?: number;
  is_party_hq?: number;
  incumbency_status?: 'incumbent' | 'candidate' | 'unknown' | '';
}

export type ReconcileStatus = 'both_matched' | 'both_mismatch' | 'self_only' | 'counterparty_only';

export interface GraphEdgeRow {
  fiscal_year: string;
  edge_id: string;
  source_id: string;
  target_id: string;
  edge_type: EdgeType;
  amount: number;
  tx_count: number;
  lod_tier: number;
  category: string;
  source_pdf_name: string;
  source_pdf_url: string;
  report_uid?: number;
  reconcile_status?: ReconcileStatus;
  counterparty_amount?: number;
  counterparty_pdf_url?: string;
}

export interface WorldBounds {
  min_x: number;
  max_x: number;
  min_y: number;
  max_y: number;
}

export interface SpatialTileSpec {
  key: string;
  tx: number;
  ty: number;
  min_x: number;
  max_x: number;
  min_y: number;
  max_y: number;
  files: string[];
  node_count: number;
  edge_count: number;
}

export interface TileLevelSpec {
  z: number;
  lod: number;
  cols: number;
  rows: number;
  max_ratio: number;
  tiles: SpatialTileSpec[];
}

export interface TileIndexManifest {
  fiscal_year: string;
  bounds: WorldBounds;
  levels: TileLevelSpec[];
}

export interface ViewportState {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  ratio: number;
}

export interface OrgCategoryBreakdown {
  dues_amount: number;
  donation_individual: number;
  donation_corp: number;
  donation_political_org: number;
  donation_anonymous: number;
  business_income_total: number;
  loan_income_total: number;
  grant_income_total: number;
  other_income_total: number;
  ordinary_expense_total: number;
  political_expense_total: number;
  is_source_error?: boolean;
  source_error_note?: string;
}

export interface NodeNeighborsResponse {
  node: GraphNodeRow | null;
  neighbors: GraphNodeRow[];
  edges: GraphEdgeRow[];
  other_income_amount?: number;
  other_expense_amount?: number;
  breakdown?: OrgCategoryBreakdown | null;
}

export type FeedbackIssueType = 'amount_error' | 'merge_error' | 'category_error' | 'other';
export type FeedbackStatus = 'open' | 'resolved';

export interface OcrFeedbackItem {
  feedback_id: number;
  fiscal_year: string;
  report_uid: number | null;
  node_id: string;
  label: string;
  node_type: string;
  issue_type: FeedbackIssueType;
  note: string | null;
  source_pdf_name: string | null;
  source_pdf_url: string | null;
  status: FeedbackStatus;
  created_at: string;
  updated_at: string;
}

export type ExpenseCategoryFilter = 'all' | 'donation' | 'political' | 'operating';

export interface FilterState {
  fiscalYear: string;
  party: string;
  minAmount: number;
  showIndividuals: boolean;
  showEdges: boolean;
  flowFilter: 'all' | 'income' | 'expense';
  expenseCategoryFilter: ExpenseCategoryFilter;
}

export type AppRoute = 'flow' | 'donors' | 'venues' | 'quality';

export interface DonorGiftRecord {
  mid: string;
  party: string;
  amt: number;
  cnt: number;
}

export interface DonorRecord {
  k: string;
  t: string;
  p: string;
  o: string;
  total: number;
  gifts: DonorGiftRecord[];
}

export interface DonorMemberMeta {
  id: string;
  node_id: string;
  name: string;
  party: string;
  house: string;
  constituency?: string;
}

export interface DonorPartyMeta {
  name: string;
  official_name: string;
  node_id: string;
  color: string;
}

export interface PreaggDonorRatioItem {
  name: string;
  count: number;
  amount: number;
  ratio: number;
  amountRatio: number;
  byParty?: Record<string, number>;
  amountByParty?: Record<string, number>;
}

export interface PreaggDonorScopeBucket {
  uniqueCount: number;
  totalAmount: number;
  avgAmount: number | null;
  orgCount?: number;
  memberCount: number;
  partyOrder?: string[];
  partyOrderByAmount?: string[];
  occupations: PreaggDonorRatioItem[];
  prefectures: PreaggDonorRatioItem[];
}

export interface PreaggPartyTopItem {
  name: string;
  count: number;
  amount: number;
  value: number;
  ratio: number;
}

export interface PreaggPartyComparisonRow {
  party: string;
  uniqueCount: number;
  totalAmount: number;
  avgAmount: number;
  orgCount?: number;
  memberCount: number;
  typeCounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
  typeAmounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
  topOccupationsByCount: PreaggPartyTopItem[];
  topOccupationsByAmount: PreaggPartyTopItem[];
  topPrefecturesByCount: PreaggPartyTopItem[];
  topPrefecturesByAmount: PreaggPartyTopItem[];
}

export interface DonorAnalyticsPayload {
  schema_version?: string;
  fiscal_year: string;
  fiscal_year_label: string;
  anonymize_individuals: boolean;
  donor_count: number;
  org_count?: number;
  gift_row_count: number;
  privacy_note: string;
  parties: DonorPartyMeta[];
  members: DonorMemberMeta[];
  party_counts?: Record<string, number>;
  member_ids_with_donors?: string[];
  overall?: Record<string, PreaggDonorScopeBucket>;
  by_party?: Record<string, Record<string, PreaggDonorScopeBucket>>;
  by_member?: Record<string, Record<string, PreaggDonorScopeBucket>>;
  party_comparison?: Record<string, PreaggPartyComparisonRow[]>;
  donors?: DonorRecord[];
}

export interface QualityBreakdownRow {
  label: string;
  total: number;
  matched: number;
  source_error?: number;
  adjusting: number;
  adjusting_rate: number;
}

export interface DataQualityDiffBucket {
  label: string;
  count: number;
  share_rate: number;
}

export interface PdfCoveragePrefRow {
  pref_code: string;
  pref_name: string;
  total_pdfs: number;
  digitized_pdfs: number;
  digitized_rate: number;
}

export interface PdfCoverageSummary {
  total_pdfs: number;
  digitized_pdfs: number;
  digitized_rate: number;
  by_prefecture: PdfCoveragePrefRow[];
}

export interface QualityOrgCoverageRow {
  key: string;
  label: string;
  total_orgs: number;
  digitized_orgs: number;
  matched_orgs: number;
  source_error_orgs?: number;
  adjusting_orgs: number;
  zero_excluded_orgs: number;
  undigitized_orgs: number;
  processed_orgs: number;
  processed_rate: number;
}

export interface QualityPriorityMatrixRow {
  priority_rank: number;
  key: string;
  label: string;
  is_known_only: boolean;
  total_orgs: number;
  zero_excluded_orgs: number | null;
  undigitized_orgs: number;
  coverage_rate: number;
  digitized_orgs: number;
  matched_orgs: number;
  source_error_orgs?: number;
  adjusting_orgs: number;
  adjusting_rate: number;
  reconcil_total_pairs: number;
  reconcil_matched_pairs: number;
  reconcil_actionable_pairs: number;
  reconcil_below_50k_pairs: number;
  reconcil_account_asymmetry_pairs?: number;
  reconcil_cross_entity_pairs?: number;
  reconcil_amount_mismatch: number;
  reconcil_omission_suspect: number;
  reconcil_undigitized?: number;
  reconcil_counterparty_missing: number;
  unlisted_actionable_orgs?: number | null;
  unlisted_non_actionable_orgs?: number | null;
  phase_label: string;
}

export interface QualityPriorityMatrixHistoryRow {
  priority_rank: number;
  key: string;
  label: string;
  total_orgs: number;
  zero_excluded_orgs: number | null;
  undigitized_orgs: number;
  coverage_rate: number;
  digitized_orgs: number;
  matched_orgs: number;
  source_error_orgs?: number;
  adjusting_orgs: number;
  adjusting_rate: number;
  reconcil_total_pairs: number;
  reconcil_matched_pairs: number;
  reconcil_actionable_pairs: number;
  reconcil_below_50k_pairs?: number | null;
  reconcil_account_asymmetry_pairs?: number | null;
  reconcil_cross_entity_pairs?: number | null;
  reconcil_amount_mismatch?: number | null;
  reconcil_omission_suspect?: number | null;
  reconcil_undigitized?: number | null;
  reconcil_counterparty_missing?: number | null;
  unlisted_actionable_orgs?: number | null;
  unlisted_non_actionable_orgs?: number | null;
}

export interface QualityPriorityMatrixHistorySnapshot {
  snapshot_id: string;
  recorded_at: string;
  label: string;
  rows: QualityPriorityMatrixHistoryRow[];
}

export interface QualityMeceHistoryRow {
  category_order: number;
  key: string;
  label: string;
  has_reconcil_split: boolean;
  verified_full: number;
  matched_no_unmatch: number;
  matched_has_unmatch: number;
  source_error?: number;
  adjusting: number;
  zero_excluded: number;
  undigitized: number;
  total_orgs: number;
}

export interface QualityMeceHistorySnapshot {
  snapshot_id: string;
  recorded_at: string;
  label: string;
  rows: QualityMeceHistoryRow[];
}

export interface SourceErrorItem {
  report_uid: number;
  org_id: string;
  org_name: string;
  org_category: string;
  diff_amount: number;
  income_diff: number;
  expense_diff: number;
  note: string;
  pdf_url: string;
}

export interface DataQualityPayload {
  fiscal_year: string;
  fiscal_year_label: string;
  generated_at: string;
  summary: {
    org_total: number;
    org_matched: number;
    org_source_error?: number;
    org_source_error_rate?: number;
    org_adjusting: number;
    org_adjusting_rate: number;
    report_total: number;
    report_exact_match: number;
    report_exact_match_rate: number;
    report_source_error?: number;
  };
  by_category: QualityBreakdownRow[];
  by_flags: {
    fund_management_1: QualityBreakdownRow;
    fund_management_0: QualityBreakdownRow;
    diet_related_1: QualityBreakdownRow;
    diet_related_0: QualityBreakdownRow;
  };
  by_flag_cross: QualityBreakdownRow[];
  by_law_clause: QualityBreakdownRow[];
  by_mismatch_type: {
    income_only: number;
    expense_only: number;
    both: number;
  };
  by_diff_bucket: DataQualityDiffBucket[];
  source_error_items?: SourceErrorItem[];
  pdf_coverage?: PdfCoverageSummary | null;
  coverage_summary?: QualityOrgCoverageRow | null;
  coverage_by_category?: QualityOrgCoverageRow[];
  coverage_by_attribute?: QualityOrgCoverageRow[];
  coverage_by_prefecture?: QualityOrgCoverageRow[];
  priority_matrix?: QualityPriorityMatrixRow[];
  priority_matrix_history?: QualityPriorityMatrixHistorySnapshot[];
  mece_history?: QualityMeceHistorySnapshot[];
}

export interface DiningVenueParty {
  party: string;
  amount: number;
}

export interface DiningVenueOrg {
  org_id: string;
  org_name: string;
  party: string;
  amount: number;
  tx_count: number;
  pdf_url: string;
}

export interface DiningVenueItem {
  venue_id: string;
  venue_name: string;
  prefecture: string;
  address: string;
  lat: number | null;
  lng: number | null;
  org_count: number;
  tx_count: number;
  total_amount: number;
  avg_amount: number;
  top_parties: DiningVenueParty[];
  top_orgs: DiningVenueOrg[];
}

export interface DiningVenuesPayload {
  fiscal_year: string;
  fiscal_year_label: string;
  generated_at: string;
  summary: {
    venue_count: number;
    geocoded_count: number;
    total_amount: number;
    total_tx_count: number;
  };
  prefectures: string[];
  parties: string[];
  party_colors: Record<string, string>;
  venues: DiningVenueItem[];
}
