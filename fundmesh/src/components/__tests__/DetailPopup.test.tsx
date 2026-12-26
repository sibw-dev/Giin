// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { DetailPopup } from '../DetailPopup';
import * as api from '../../lib/api';
import type { GraphEdgeRow, GraphNodeRow, OrgCategoryBreakdown } from '../../types/graph';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const orgNode: GraphNodeRow = {
  fiscal_year: 'R7',
  node_id: 'D000000000001',
  node_type: 'organization',
  label: 'テスト選挙区支部',
  party_name: '自民',
  color: '#D32F2F',
  x: 0,
  y: 0,
  size: 12,
  total_in: 1_000_000,
  total_out: 500_000,
  total_volume: 1_500_000,
  lod_tier: 1,
  org_category: '政党の支部',
  is_fund_management_org: 0,
  is_diet_member_related_org: 1,
  law_clause: '1号',
  prefecture: '東京都',
  occupation: '',
  diet_member_id: '',
  house: '',
  source_pdf_name: '2025_東京都_テスト選挙区支部.pdf',
  source_pdf_url: 'https://example.com/test_branch.pdf',
  report_uid: 101,
  has_report: 1,
  is_party_hq: 0,
};

const peerMatched: GraphNodeRow = {
  ...orgNode,
  node_id: 'D000000000002',
  label: '一致後援会',
  org_category: 'その他の政治団体',
  source_pdf_name: 'matched.pdf',
  source_pdf_url: 'https://example.com/matched.pdf',
};

const peerMismatch: GraphNodeRow = {
  ...orgNode,
  node_id: 'D000000000003',
  label: '不一致政治連盟',
  org_category: 'その他の政治団体',
  source_pdf_name: 'mismatch.pdf',
  source_pdf_url: 'https://example.com/mismatch.pdf',
};

const mismatchedBreakdown: OrgCategoryBreakdown = {
  dues_amount: 100_000,
  donation_individual: 0,
  donation_corp: 0,
  donation_political_org: 0,
  donation_anonymous: 0,
  business_income_total: 0,
  loan_income_total: 0,
  grant_income_total: 0,
  other_income_total: 0,
  ordinary_expense_total: 500_000,
  political_expense_total: 0,
};

const sampleEdges: GraphEdgeRow[] = [
  {
    fiscal_year: 'R7',
    edge_id: 'e1',
    source_id: peerMatched.node_id,
    target_id: orgNode.node_id,
    edge_type: 'income',
    amount: 200_000,
    tx_count: 1,
    lod_tier: 1,
    category: '寄附',
    source_pdf_name: 'test_branch.pdf',
    source_pdf_url: 'https://example.com/test_branch.pdf',
  },
  {
    fiscal_year: 'R7',
    edge_id: 'e2',
    source_id: peerMatched.node_id,
    target_id: orgNode.node_id,
    edge_type: 'expense',
    amount: 200_000,
    tx_count: 1,
    lod_tier: 1,
    category: '寄附',
    source_pdf_name: 'matched.pdf',
    source_pdf_url: 'https://example.com/matched.pdf',
  },
  {
    fiscal_year: 'R7',
    edge_id: 'e3',
    source_id: peerMismatch.node_id,
    target_id: orgNode.node_id,
    edge_type: 'income',
    amount: 300_000,
    tx_count: 1,
    lod_tier: 1,
    category: '寄附',
    source_pdf_name: 'test_branch.pdf',
    source_pdf_url: 'https://example.com/test_branch.pdf',
  },
  {
    fiscal_year: 'R7',
    edge_id: 'e4',
    source_id: peerMismatch.node_id,
    target_id: orgNode.node_id,
    edge_type: 'expense',
    amount: 450_000,
    tx_count: 1,
    lod_tier: 1,
    category: '寄附',
    source_pdf_name: 'mismatch.pdf',
    source_pdf_url: 'https://example.com/mismatch.pdf',
  },
];

const lookup = (id: string) =>
  [orgNode, peerMatched, peerMismatch].find((n) => n.node_id === id);

describe('DetailPopup smoke tests', () => {
  it('renders nothing when neither node nor edge is selected', () => {
    vi.spyOn(api, 'isLocalhostClient').mockReturnValue(false);
    const { container } = render(
      <DetailPopup
        selectedNode={null}
        selectedEdge={null}
        getNodeById={() => undefined}
        neighborEdges={[]}
        isLoadingNeighbors={false}
        onClose={() => {}}
        onFocusNode={() => {}}
      />
    );
    expect(container.innerHTML).toBe('');
  });

  it('shows PDF link, adjustment warning, and hides local feedback UI in production', () => {
    vi.spyOn(api, 'isLocalhostClient').mockReturnValue(false);
    render(
      <DetailPopup
        selectedNode={orgNode}
        selectedEdge={null}
        getNodeById={lookup}
        neighborEdges={sampleEdges}
        breakdown={mismatchedBreakdown}
        isLoadingNeighbors={false}
        onClose={() => {}}
        onFocusNode={() => {}}
      />
    );

    expect(screen.getByText('テスト選挙区支部')).toBeTruthy();
    const pdfLink = screen.getByRole('link', { name: /2025_東京都_テスト選挙区支部\.pdf/ });
    expect(pdfLink.getAttribute('href')).toBe('https://example.com/test_branch.pdf');
    expect(screen.getByText(/データ調整中（本年の収支とカテゴリ内訳合計が一致していません）/)).toBeTruthy();
    expect(screen.queryByText(/目視レビュー記録/)).toBeNull();
  });

  it('shows local visual review feedback UI when running on localhost', async () => {
    vi.spyOn(api, 'isLocalhostClient').mockReturnValue(true);
    vi.spyOn(api, 'fetchNodeFeedback').mockResolvedValue([]);
    render(
      <DetailPopup
        selectedNode={orgNode}
        selectedEdge={null}
        getNodeById={lookup}
        neighborEdges={[]}
        isLoadingNeighbors={false}
        onClose={() => {}}
        onFocusNode={() => {}}
      />
    );

    expect(await screen.findByText(/目視レビュー記録/)).toBeTruthy();
  });

  it('shows violet 原本記載ミス badge and explanation note instead of データ調整中 when flagged', () => {
    vi.spyOn(api, 'isLocalhostClient').mockReturnValue(false);
    const sourceErrorBreakdown: OrgCategoryBreakdown = {
      ...mismatchedBreakdown,
      is_source_error: true,
      source_error_note: '公開原本の党費・会費欄が空欄（原本差額 ¥48,400）',
    };
    render(
      <DetailPopup
        selectedNode={orgNode}
        selectedEdge={null}
        getNodeById={lookup}
        neighborEdges={sampleEdges}
        breakdown={sourceErrorBreakdown}
        isLoadingNeighbors={false}
        onClose={() => {}}
        onFocusNode={() => {}}
      />
    );

    expect(screen.getByText('原本記載ミス')).toBeTruthy();
    expect(screen.getByText(/原本記載ミス（公開原本上の記載不整合）/)).toBeTruthy();
    expect(screen.getByText(/公開原本の党費・会費欄が空欄（原本差額 ¥48,400）/)).toBeTruthy();
    expect(screen.queryByText(/データ調整中（本年の収支とカテゴリ内訳合計が一致していません）/)).toBeNull();
  });
});
