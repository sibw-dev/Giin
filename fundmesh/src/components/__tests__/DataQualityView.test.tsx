// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DataQualityView } from '../DataQualityView';
import * as api from '../../lib/api';
import type { DataQualityPayload, QualityOrgCoverageRow } from '../../types/graph';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.localStorage.clear();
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
  priority_matrix: [
    {
      priority_rank: 3,
      key: 'diet_member_related',
      label: '国会議員関係政治団体',
      is_known_only: false,
      total_orgs: 2751,
      zero_excluded_orgs: 156,
      undigitized_orgs: 0,
      coverage_rate: 100.0,
      digitized_orgs: 2595,
      matched_orgs: 2026,
      adjusting_orgs: 569,
      adjusting_rate: 21.9,
      reconcil_total_pairs: 13956,
      reconcil_matched_pairs: 1267,
      reconcil_actionable_pairs: 6621,
      reconcil_below_50k_pairs: 6068,
      reconcil_amount_mismatch: 1666,
      reconcil_omission_suspect: 3666,
      reconcil_undigitized: 239,
      reconcil_counterparty_missing: 1050,
      phase_label: 'データ化済・調整中＆突合残',
    },
    {
      priority_rank: 4,
      key: 'party_branch',
      label: '政党の支部',
      is_known_only: false,
      total_orgs: 8126,
      zero_excluded_orgs: 245,
      undigitized_orgs: 0,
      coverage_rate: 100.0,
      digitized_orgs: 7881,
      matched_orgs: 4153,
      adjusting_orgs: 3728,
      adjusting_rate: 47.3,
      reconcil_total_pairs: 20436,
      reconcil_matched_pairs: 1938,
      reconcil_actionable_pairs: 13038,
      reconcil_below_50k_pairs: 5460,
      reconcil_amount_mismatch: 3978,
      reconcil_omission_suspect: 5603,
      reconcil_undigitized: 280,
      reconcil_counterparty_missing: 3177,
      phase_label: 'データ化済・調整中＆突合残',
    },
    {
      priority_rank: 5,
      key: 'transacting_with_p1_4',
      label: '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)',
      is_known_only: true,
      total_orgs: 8143,
      zero_excluded_orgs: null,
      undigitized_orgs: 6163,
      coverage_rate: 24.3,
      digitized_orgs: 1980,
      matched_orgs: 1215,
      adjusting_orgs: 765,
      adjusting_rate: 38.6,
      reconcil_total_pairs: 16330,
      reconcil_matched_pairs: 1108,
      reconcil_actionable_pairs: 9814,
      reconcil_below_50k_pairs: 5408,
      reconcil_amount_mismatch: 828,
      reconcil_omission_suspect: 2761,
      reconcil_undigitized: 1910,
      reconcil_counterparty_missing: 4315,
      phase_label: '相手先特定・データ化/名寄せ待ち',
    },
  ],
  priority_matrix_history: [
    {
      snapshot_id: '2026-12-22_drop129',
      recorded_at: '2026-12-22',
      label: '12/22 (Drop 129)',
      rows: [
        {
          priority_rank: 1, key: 'party', label: '政党',
          total_orgs: 13, zero_excluded_orgs: 0, undigitized_orgs: 0, coverage_rate: 100.0,
          digitized_orgs: 13, matched_orgs: 13, adjusting_orgs: 0, adjusting_rate: 0.0,
          reconcil_total_pairs: 100, reconcil_matched_pairs: 20, reconcil_actionable_pairs: 50,
        },
        {
          priority_rank: 3, key: 'diet_related', label: '国会議員関係政治団体',
          total_orgs: 2751, zero_excluded_orgs: 156, undigitized_orgs: 0, coverage_rate: 100.0,
          digitized_orgs: 2595, matched_orgs: 2026, adjusting_orgs: 569, adjusting_rate: 21.9,
          reconcil_total_pairs: 13956, reconcil_matched_pairs: 1267, reconcil_actionable_pairs: 6621,
        },
        {
          priority_rank: 6, key: 'fund_mgmt', label: '資金管理団体',
          total_orgs: 11352, zero_excluded_orgs: 186, undigitized_orgs: 9332, coverage_rate: 17.8,
          digitized_orgs: 1834, matched_orgs: 1531, adjusting_orgs: 303, adjusting_rate: 16.5,
          reconcil_total_pairs: 5000, reconcil_matched_pairs: 500, reconcil_actionable_pairs: 2000,
        },
      ],
    },
    {
      snapshot_id: '2026-12-24_drop143',
      recorded_at: '2026-12-24',
      label: '12/24 (Drop 143)',
      rows: [
        {
          priority_rank: 1, key: 'party', label: '政党',
          total_orgs: 13, zero_excluded_orgs: 0, undigitized_orgs: 0, coverage_rate: 100.0,
          digitized_orgs: 13, matched_orgs: 13, adjusting_orgs: 0, adjusting_rate: 0.0,
          reconcil_total_pairs: 100, reconcil_matched_pairs: 20, reconcil_actionable_pairs: 50,
        },
        {
          priority_rank: 3, key: 'diet_related', label: '国会議員関係政治団体',
          total_orgs: 2969, zero_excluded_orgs: 156, undigitized_orgs: 0, coverage_rate: 100.0,
          digitized_orgs: 2813, matched_orgs: 2545, adjusting_orgs: 268, adjusting_rate: 9.5,
          reconcil_total_pairs: 14247, reconcil_matched_pairs: 1281, reconcil_actionable_pairs: 6770,
        },
        {
          priority_rank: 6, key: 'fund_mgmt', label: '資金管理団体',
          total_orgs: 6638, zero_excluded_orgs: 2741, undigitized_orgs: 0, coverage_rate: 100.0,
          digitized_orgs: 3897, matched_orgs: 3021, adjusting_orgs: 876, adjusting_rate: 22.5,
          reconcil_total_pairs: 7660, reconcil_matched_pairs: 718, reconcil_actionable_pairs: 2770,
        },
      ],
    },
  ],
  mece_history: [
    {
      snapshot_id: '2026-12-22_drop129',
      recorded_at: '2026-12-22',
      label: '12/22 (Drop 129)',
      rows: [
        { category_order: 1, key: 'party', label: '政党', has_reconcil_split: false, verified_full: 0, matched_no_unmatch: 0, matched_has_unmatch: 13, adjusting: 0, zero_excluded: 0, undigitized: 0, total_orgs: 13 },
        { category_order: 3, key: 'party_branch', label: '政党の支部', has_reconcil_split: false, verified_full: 0, matched_no_unmatch: 0, matched_has_unmatch: 4153, adjusting: 3728, zero_excluded: 245, undigitized: 0, total_orgs: 8126 },
        { category_order: 4, key: 'other_org', label: 'その他の政治団体', has_reconcil_split: false, verified_full: 0, matched_no_unmatch: 0, matched_has_unmatch: 4214, adjusting: 1905, zero_excluded: 2150, undigitized: 37271, total_orgs: 45540 },
      ],
    },
    {
      snapshot_id: '2026-12-24_drop143',
      recorded_at: '2026-12-24',
      label: '12/24 (Drop 143)',
      rows: [
        { category_order: 1, key: 'party', label: '政党', has_reconcil_split: true, verified_full: 1, matched_no_unmatch: 1, matched_has_unmatch: 11, adjusting: 0, zero_excluded: 0, undigitized: 0, total_orgs: 13 },
        { category_order: 3, key: 'party_branch', label: '政党の支部', has_reconcil_split: true, verified_full: 220, matched_no_unmatch: 979, matched_has_unmatch: 3430, adjusting: 3271, zero_excluded: 245, undigitized: 0, total_orgs: 8145 },
        { category_order: 4, key: 'other_org', label: 'その他の政治団体', has_reconcil_split: true, verified_full: 535, matched_no_unmatch: 5552, matched_has_unmatch: 2471, adjusting: 4240, zero_excluded: 3384, undigitized: 29263, total_orgs: 45445 },
      ],
    },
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

    expect((await screen.findAllByText('政治資金団体')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('属性別・優先順位別 データ整備状況 Matrix')).toBeTruthy();
    expect(screen.getAllByText('国会議員関係政治団体').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('政党の支部').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('その他の政治団体').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('資金管理団体')).toBeTruthy();
    expect(screen.getByText('総務省')).toBeTruthy();
    expect(screen.getByText('東京都')).toBeTruthy();

    const matrixSection = screen.getByText('属性別・優先順位別 データ整備状況 Matrix').closest('section')!;
    const headers = Array.from(matrixSection.querySelectorAll('thead th')).map((th) => th.textContent?.trim());
    expect(headers).toEqual([
      '優先順位',
      '属性（非 MECE）',
      '総団体数',
      '0円除外',
      '未データ化',
      'カバー率',
      'データ化済 (総括表一致 / 原本ミス / 総括表不一致)',
      '総括表不一致率',
      '団体間突合ペア (一致 / 法定基準差 / 科目差 / 名義差 / 要解消)',
      '非一致内訳 (金額不一致 / 片側漏れ / 未データ化 / 相手先欠落)',
      '整備フェーズ',
    ]);
    const bodyRows = Array.from(matrixSection.querySelectorAll('tbody tr'));
    expect(bodyRows.length).toBe(3);
    expect(bodyRows[0].textContent).toContain('3');
    expect(bodyRows[0].textContent).toContain('国会議員関係政治団体');
    expect(bodyRows[1].textContent).toContain('4');
    expect(bodyRows[1].textContent).toContain('政党の支部');
    expect(bodyRows[2].textContent).toContain('(既知)');
    expect(bodyRows[2].textContent).toContain('—');

    // Time-series trend chart rendered with metric switching and priority chips
    expect(screen.getByText('優先順位別 データ整備状況の推移（時系列）')).toBeTruthy();
    expect(screen.getByRole('img', { name: '優先順位別 総括表不一致率 (%) 時系列グラフ' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: 'カバー率 (%)' }));
    expect(screen.getByRole('img', { name: '優先順位別 カバー率 (%) 時系列グラフ' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: '総括表一致団体数' }));
    expect(screen.getByRole('img', { name: '優先順位別 総括表一致団体数 時系列グラフ' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: '突合一致ペア数' }));
    expect(screen.getByRole('img', { name: '優先順位別 突合一致ペア数 時系列グラフ' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: '要解消ペア数' }));
    expect(screen.getByRole('img', { name: '優先順位別 要解消ペア数 時系列グラフ' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: '突合解消率 (%)' }));
    expect(screen.getByRole('img', { name: '優先順位別 突合解消率 (%) 時系列グラフ' })).toBeTruthy();

    const p1Chip = screen.getByRole('button', { name: 'P1 政党' });
    expect(p1Chip.getAttribute('aria-pressed')).toBe('false');
    fireEvent.click(p1Chip);
    expect(p1Chip.getAttribute('aria-pressed')).toBe('true');

    // MECE 4-category stacked area chart controls
    expect(screen.getByText('MECE 4区分 積み上げ面グラフ（品質階層別）')).toBeTruthy();
    expect(screen.getByRole('img', { name: 'MECE 4区分 積み上げ面グラフ（実数）' })).toBeTruthy();

    fireEvent.click(screen.getByRole('tab', { name: '構成比 (%)' }));
    expect(screen.getByRole('img', { name: 'MECE 4区分 積み上げ面グラフ（構成比）' })).toBeTruthy();

    const branchChip = screen.getByRole('button', { name: '政党の支部' });
    fireEvent.click(branchChip);
    expect(branchChip.getAttribute('aria-pressed')).toBe('true');

    const undigToggle = screen.getByLabelText('未データ化を含める') as HTMLInputElement;
    expect(undigToggle.checked).toBe(true);
    fireEvent.click(undigToggle);
    expect(undigToggle.checked).toBe(false);
  });

  it('renders Mekuru brand title and collapses/expands the top header menu', async () => {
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

    expect(await screen.findByText('メクル（Mekuru）')).toBeTruthy();
    expect(screen.getByRole('navigation', { name: 'コンテンツ切替' })).toBeTruthy();

    const collapseBtn = document.getElementById('toggle-header-collapse')!;
    expect(collapseBtn).toBeTruthy();
    fireEvent.click(collapseBtn);
    expect(screen.queryByRole('navigation', { name: 'コンテンツ切替' })).toBeNull();
    expect(window.localStorage.getItem('mekuru_header_collapsed')).toBe('1');

    const expandBtn = document.getElementById('toggle-header-collapse')!;
    fireEvent.click(expandBtn);
    expect(screen.getByRole('navigation', { name: 'コンテンツ切替' })).toBeTruthy();
    expect(window.localStorage.getItem('mekuru_header_collapsed')).toBe('0');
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

  it('renders 原本記載ミス section and priority matrix column when present', async () => {
    const payloadWithSourceError: DataQualityPayload = {
      ...samplePayload,
      summary: {
        ...samplePayload.summary,
        org_source_error: 2,
        org_source_error_rate: 2.0,
        report_source_error: 2,
      },
      priority_matrix: samplePayload.priority_matrix?.map((r) =>
        r.priority_rank === 4
          ? { ...r, adjusting_orgs: 0, adjusting_rate: 0.0, source_error_orgs: 2 }
          : r
      ),
      source_error_items: [
        {
          report_uid: 4911,
          org_id: 'D000000020755',
          org_name: '自由民主党山口県防府市第二支部',
          org_category: '政党の支部',
          diff_amount: 48400,
          income_diff: 48400,
          expense_diff: 0,
          note: '公開原本の党費・会費欄が空欄のため差額発生',
          pdf_url: 'https://example.com/u4911.pdf',
        },
        {
          report_uid: 11039,
          org_id: 'D000000016052',
          org_name: '公明党西高知総支部',
          org_category: '政党の支部',
          diff_amount: 530,
          income_diff: 530,
          expense_diff: 0,
          note: 'その6未添付による原本差額',
          pdf_url: 'https://example.com/u11039.pdf',
        },
      ],
    };
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue(payloadWithSourceError);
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

    expect(await screen.findByText(/原本記載ミス（公開原本上の記載不整合）: 2 件/)).toBeTruthy();
    expect(screen.getByText('自由民主党山口県防府市第二支部')).toBeTruthy();
    expect(screen.getByText('公明党西高知総支部')).toBeTruthy();
    expect(screen.getByText('公開原本の党費・会費欄が空欄のため差額発生')).toBeTruthy();
  });

  it('renders 5-bucket and 4-bucket breakdown in trend chart for new snapshots', async () => {
    const payloadWithBuckets: DataQualityPayload = {
      ...samplePayload,
      priority_matrix_history: [
        {
          snapshot_id: '2026-12-26_drop187',
          recorded_at: '2026-12-26',
          label: '12/26 (Drop 187)',
          rows: [
            {
              priority_rank: 4,
              key: 'party_branch',
              label: '政党の支部',
              total_orgs: 8249,
              zero_excluded_orgs: 245,
              undigitized_orgs: 0,
              coverage_rate: 100.0,
              digitized_orgs: 8004,
              matched_orgs: 8002,
              source_error_orgs: 2,
              adjusting_orgs: 0,
              adjusting_rate: 0.0,
              reconcil_total_pairs: 20793,
              reconcil_matched_pairs: 5393,
              reconcil_actionable_pairs: 10262,
              reconcil_below_50k_pairs: null,
              reconcil_account_asymmetry_pairs: null,
              reconcil_cross_entity_pairs: null,
              reconcil_amount_mismatch: null,
              reconcil_omission_suspect: null,
              reconcil_undigitized: null,
              reconcil_counterparty_missing: null,
            },
          ],
        },
        {
          snapshot_id: '2026-12-27_auto',
          recorded_at: '2026-12-27',
          label: '12/27 (最新)',
          rows: [
            {
              priority_rank: 4,
              key: 'party_branch',
              label: '政党の支部',
              total_orgs: 8249,
              zero_excluded_orgs: 245,
              undigitized_orgs: 0,
              coverage_rate: 100.0,
              digitized_orgs: 8004,
              matched_orgs: 8002,
              source_error_orgs: 2,
              adjusting_orgs: 0,
              adjusting_rate: 0.0,
              reconcil_total_pairs: 20644,
              reconcil_matched_pairs: 5619,
              reconcil_actionable_pairs: 9800,
              reconcil_below_50k_pairs: 5128,
              reconcil_account_asymmetry_pairs: 89,
              reconcil_cross_entity_pairs: 8,
              reconcil_amount_mismatch: 2998,
              reconcil_omission_suspect: 4015,
              reconcil_undigitized: 233,
              reconcil_counterparty_missing: 2554,
            },
          ],
        },
      ],
    };
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue(payloadWithBuckets);
    render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="light"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );

    expect(await screen.findByText('優先順位別 データ整備状況の推移（時系列）')).toBeTruthy();
    // Switch to pair metric and check 5-bucket + 4-bucket detail text for latest snapshot
    fireEvent.click(screen.getByRole('tab', { name: '突合一致ペア数' }));
    const trendSection = document.getElementById('priority-matrix-trend-section')!;
    expect(trendSection.textContent).toContain('法定 5,128');
    expect(trendSection.textContent).toContain('科目 89');
    expect(trendSection.textContent).toContain('名義 8');
    expect(trendSection.textContent).toContain('要解消 9,800');
    expect(trendSection.textContent).toContain('内訳[金額 2,998・漏れ 4,015・未データ 233・欠落 2,554]');
    // Only one (最新) label should exist in the chart section
    expect((trendSection.textContent?.match(/\(最新\)/g) || []).length).toBeGreaterThanOrEqual(1);
    const xLabels = Array.from(trendSection.querySelectorAll('svg text')).map((el) =>
      Array.from(el.querySelectorAll('tspan')).map((ts) => ts.textContent || '')
    );
    expect(xLabels.filter((parts) => parts.length === 2 && parts[1] === '最新').length).toBe(1);
  });

  it('renders P5 unlisted split cleanly in 2 lines without duplication and hides zeros', async () => {
    const p5SplitPayload: DataQualityPayload = {
      ...samplePayload,
      priority_matrix: [
        {
          priority_rank: 5,
          key: 'transacting_with_p1_4',
          label: '上記 1〜4 いずれかと資金授受のある政治団体 (1〜4除く)',
          is_known_only: false,
          total_orgs: 3216,
          zero_excluded_orgs: 27,
          undigitized_orgs: 0,
          coverage_rate: 100.0,
          digitized_orgs: 3189,
          matched_orgs: 2373,
          source_error_orgs: 1,
          adjusting_orgs: 815,
          adjusting_rate: 25.6,
          reconcil_total_pairs: 12462,
          reconcil_matched_pairs: 2436,
          reconcil_actionable_pairs: 5133,
          reconcil_below_50k_pairs: 4683,
          reconcil_account_asymmetry_pairs: 200,
          reconcil_cross_entity_pairs: 10,
          reconcil_amount_mismatch: 801,
          reconcil_omission_suspect: 2383,
          reconcil_undigitized: 0,
          reconcil_counterparty_missing: 1949,
          unlisted_actionable_orgs: 1643,
          unlisted_non_actionable_orgs: 1899,
          phase_label: '公開カタログ分 100% データ化済・総括表不一致 815（未収載: 要対応 1,643 / 5万円以下等 1,899）',
        },
      ],
    };
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue(p5SplitPayload);
    const { unmount } = render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="light"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );
    const matrixSection = (await screen.findByText('属性別・優先順位別 データ整備状況 Matrix')).closest('section')!;
    expect(matrixSection.textContent).toContain('公開カタログ分 100% データ化済・総括表不一致 815');
    expect(matrixSection.textContent).not.toContain('（未収載:');
    const actSpan = screen.getByText('要対応 1,643');
    expect(actSpan.className).toContain('text-amber-500');
    expect(screen.getByText('5万円以下等 1,899')).toBeTruthy();
    unmount();

    // Case: actionable == 0, non-actionable > 0 -> emerald
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue({
      ...p5SplitPayload,
      priority_matrix: [
        {
          ...p5SplitPayload.priority_matrix![0],
          unlisted_actionable_orgs: 0,
          unlisted_non_actionable_orgs: 10,
          phase_label: '公開カタログ分 100% 完了（未収載: 要対応 0 / 5万円以下等 10）',
        },
      ],
    });
    const r2 = render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="dark"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );
    const zeroActSpan = await screen.findByText('要対応 0');
    expect(zeroActSpan.className).toContain('text-emerald-500');
    expect(screen.getByText('5万円以下等 10')).toBeTruthy();
    r2.unmount();

    // Case: both == 0 -> omit 2nd line (BAN-02)
    vi.spyOn(api, 'fetchDataQuality').mockResolvedValue({
      ...p5SplitPayload,
      priority_matrix: [
        {
          ...p5SplitPayload.priority_matrix![0],
          unlisted_actionable_orgs: 0,
          unlisted_non_actionable_orgs: 0,
          phase_label: '公開カタログ分 100% 完了（未収載: 要対応 0 / 5万円以下等 0）',
        },
      ],
    });
    render(
      <DataQualityView
        years={[{ fiscal_year: 'R7', label: '令和7年', org_count: 100, node_count: 500, edge_count: 800, total_income: 1000, total_expense: 900 }]}
        fiscalYear="R7"
        theme="light"
        onChangeFiscalYear={() => {}}
        onToggleTheme={() => {}}
        onNavigate={() => {}}
      />
    );
    const phaseCell = (await screen.findByText('公開カタログ分 100% 完了')).closest('td')!;
    expect(phaseCell.textContent).not.toContain('5万円以下等');
    expect(phaseCell.textContent).not.toContain('要対応 0');
    expect(phaseCell.textContent).not.toContain('未収載:');
  });
});
