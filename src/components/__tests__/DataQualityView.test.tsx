// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { DataQualityView } from '../DataQualityView';
import * as api from '../../lib/api';
import type { DataQualityPayload, QualityOrgCoverageRow } from '../../types/graph';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const mkCov = (
  key: string,
  label: string,
  matched: number,
  adjusting: number,
  zeroEx: number,
  undig: number
): QualityOrgCoverageRow => {
  const digitized = matched + adjusting;
  const processed = digitized + zeroEx;
  const total = processed + undig;
  return {
    key,
    label,
    total_orgs: total,
    digitized_orgs: digitized,
    matched_orgs: matched,
    adjusting_orgs: adjusting,
    zero_excluded_orgs: zeroEx,
    undigitized_orgs: undig,
    processed_orgs: processed,
    processed_rate: total > 0 ? (processed / total) * 100 : 0,
  };
};

const zeroBd = {
  label: '',
  total: 0,
  matched: 0,
  adjusting: 0,
  adjusting_rate: 0,
  org_total: 0,
  org_matched: 0,
  org_adjusting: 0,
  org_adjusting_rate: 0,
  report_total: 0,
  report_exact_match: 0,
  report_exact_match_rate: 0,
};

const samplePayload: DataQualityPayload = {
  fiscal_year: 'R7',
  fiscal_year_label: '令和7年',
  generated_at: '2026-12-21T05:00:00Z',
  summary: {
    org_total: 100,
    org_matched: 70,
    org_adjusting: 10,
    org_adjusting_rate: 10.0,
    report_total: 100,
    report_exact_match: 70,
    report_exact_match_rate: 70.0,
  },
  by_category: [],
  by_flags: {
    fund_management_1: zeroBd,
    fund_management_0: zeroBd,
    diet_related_1: zeroBd,
    diet_related_0: zeroBd,
  },
  by_flag_cross: [],
  by_law_clause: [],
  by_mismatch_type: { income_only: 4, expense_only: 3, both: 3 },
  by_diff_bucket: [{ label: '1万円未満', count: 10, share_rate: 100.0 }],
  coverage_summary: mkCov('all', '合計', 70, 10, 15, 5),
  coverage_by_category: [
    mkCov('政党', '政党', 10, 0, 0, 0),
    mkCov('政治資金団体', '政治資金団体', 5, 0, 0, 0),
    mkCov('政党の支部', '政党の支部', 40, 5, 5, 0),
    mkCov('その他の政治団体', 'その他の政治団体', 15, 5, 10, 5),
  ],
  coverage_by_attribute: [
    mkCov('資金管理団体', '資金管理団体', 18, 2, 0, 0),
    mkCov('国会議員関係政治団体', '国会議員関係政治団体', 28, 2, 0, 0),
  ],
  coverage_by_prefecture: [
    mkCov('00', '総務省', 18, 2, 0, 0),
    mkCov('13', '東京都', 52, 8, 15, 5),
  ],
};

describe('DataQualityView smoke tests', () => {
  it('renders MECE 4-category, attribute, and prefecture coverage tables', async () => {
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue(samplePayload);
    render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="dark"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );

    expect(await screen.findByText('政治資金団体')).toBeTruthy();
    expect(screen.getByText('政党の支部')).toBeTruthy();
    expect(screen.getByText('その他の政治団体')).toBeTruthy();
    expect(screen.getByText('資金管理団体')).toBeTruthy();
    expect(screen.getByText('国会議員関係政治団体')).toBeTruthy();
    expect(screen.getByText('総務省')).toBeTruthy();
    expect(screen.getByText('東京都')).toBeTruthy();
  });

  it('renders an error message when fetchDataQuality fails', async () => {
    vi.spyOn(api, 'fetchDataQuality').mockRejectedValue(new Error('HTTP 500'));
    render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="dark"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );

    expect(await screen.findByText(/HTTP 500|取得に失敗/)).toBeTruthy();
  });
});
