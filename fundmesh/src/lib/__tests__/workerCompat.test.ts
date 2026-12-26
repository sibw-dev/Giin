import { describe, expect, it } from 'vitest';
import { unpackBundleJson } from '../../../worker/index';
import { aggregateCounterpartyFlows, partitionDetailEdges } from '../api';
import type { GraphEdgeRow, GraphNodeRow } from '../../types/graph';

describe('worker bundle backward compatibility', () => {
  it('decodes legacy 21-column D1 node tuple without shifting PDF URL', () => {
    const legacyNode = [
      'R7',
      'D000000028448',
      'organization',
      '神田やすたかと丸亀元気会',
      '',
      '#64748B',
      2083.82,
      -8771.32,
      25.02,
      55000,
      55000,
      110000,
      1,
      'その他の政治団体',
      '香川県',
      '',
      '',
      '',
      '3-175.pdf',
      'https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf',
      13818,
    ];
    expect(legacyNode).toHaveLength(21);

    const decoded = unpackBundleJson(JSON.stringify([legacyNode, [legacyNode], [], 0, 0]));
    expect(decoded.node).not.toBeNull();
    expect(decoded.node?.prefecture).toBe('香川県');
    expect(decoded.node?.source_pdf_name).toBe('3-175.pdf');
    expect(decoded.node?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
    expect(decoded.node?.report_uid).toBe(13818);
    expect(decoded.node?.is_fund_management_org).toBe(0);
    expect(decoded.node?.is_diet_member_related_org).toBe(0);
    expect(decoded.node?.law_clause).toBe('');

    expect(decoded.neighbors[0]?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
  });

  it('decodes current 24-column D1 node tuple accurately', () => {
    const currentNode = [
      'R7',
      'D000000028448',
      'organization',
      '神田やすたかと丸亀元気会',
      '',
      '#64748B',
      -1779.61,
      -8560.65,
      25.02,
      55000,
      55000,
      110000,
      1,
      'その他の政治団体',
      1,
      1,
      '1号',
      '香川県',
      '',
      '',
      '',
      '3-175.pdf',
      'https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf',
      13818,
    ];
    expect(currentNode).toHaveLength(24);

    const decoded = unpackBundleJson(JSON.stringify([currentNode, [], [], 0, 0]));
    expect(decoded.node?.is_fund_management_org).toBe(1);
    expect(decoded.node?.is_diet_member_related_org).toBe(1);
    expect(decoded.node?.law_clause).toBe('1号');
    expect(decoded.node?.prefecture).toBe('香川県');
    expect(decoded.node?.source_pdf_name).toBe('3-175.pdf');
    expect(decoded.node?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
    expect(decoded.node?.report_uid).toBe(13818);
    expect(decoded.node?.has_report).toBe(1);
    expect(decoded.node?.is_party_hq).toBe(0);
  });

  it('normalizes legacy 24-column corp/political_org tuple to organization with has_report=0', () => {
    const legacyPolCorp = [
      'R7',
      'D000000029559',
      'corp',
      '公明党熊本県本部',
      '公明',
      '#F59E0B',
      100,
      200,
      12,
      500000,
      0,
      500000,
      2,
      '政治団体',
      0,
      0,
      '',
      '熊本県',
      '',
      '',
      '',
      'src.pdf',
      'https://example.com/src.pdf',
      0,
    ];
    expect(legacyPolCorp).toHaveLength(24);
    const decoded = unpackBundleJson(JSON.stringify([legacyPolCorp, [], [], 0, 0]));
    expect(decoded.node?.node_type).toBe('organization');
    expect(decoded.node?.org_category).toBe('政治団体');
    expect(decoded.node?.has_report).toBe(0);
    expect(decoded.node?.is_party_hq).toBe(0);
  });

  it('decodes 26-column legacy tuple and infers incumbency_status for Diet members', () => {
    const node26 = [
      'R7',
      'M000000000001',
      'politician',
      '高市 早苗',
      '自民',
      '#E11D48',
      10,
      20,
      16,
      1000000,
      500000,
      1500000,
      1,
      '国会議員',
      0,
      0,
      '',
      '奈良県',
      '',
      '001',
      '衆議院',
      '',
      '',
      0,
      0,
      0,
    ];
    expect(node26).toHaveLength(26);
    const decoded = unpackBundleJson(JSON.stringify([node26, [], [], 0, 0]));
    expect(decoded.node?.incumbency_status).toBe('incumbent');
    expect(decoded.node?.org_category).toBe('国会議員');
  });

  it('decodes current 27-column D1 node tuple with incumbency_status accurately', () => {
    const node27 = [
      'R7',
      'M000000000999',
      'politician',
      '相川 絹二郎',
      '',
      '#64748B',
      120,
      340,
      14,
      1000000,
      0,
      1000000,
      2,
      '首長',
      0,
      0,
      '',
      '東京都',
      '東京都知事',
      '',
      '',
      '',
      '',
      0,
      0,
      0,
      'unknown',
    ];
    expect(node27).toHaveLength(27);
    const decoded = unpackBundleJson(JSON.stringify([node27, [], [], 0, 0]));
    expect(decoded.node?.node_type).toBe('politician');
    expect(decoded.node?.org_category).toBe('首長');
    expect(decoded.node?.occupation).toBe('東京都知事');
    expect(decoded.node?.incumbency_status).toBe('unknown');
  });

  it('decodes both 11-element legacy and 13-element source_error breakdown tuples', () => {
    const bd11 = [100, 200, 0, 0, 0, 0, 0, 0, 0, 50, 25];
    const dec11 = unpackBundleJson(JSON.stringify([null, [], [], 0, 0, bd11]));
    expect(dec11.breakdown?.dues_amount).toBe(100);
    expect(dec11.breakdown?.political_expense_total).toBe(25);
    expect(dec11.breakdown?.is_source_error).toBeUndefined();

    const bd13 = [700056, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, '党費・会費欄が空欄（原本差額 ¥48,400）'];
    const dec13 = unpackBundleJson(JSON.stringify([null, [], [], 0, 0, bd13]));
    expect(dec13.breakdown?.dues_amount).toBe(700056);
    expect(dec13.breakdown?.is_source_error).toBe(true);
    expect(dec13.breakdown?.source_error_note).toBe('党費・会費欄が空欄（原本差額 ¥48,400）');
  });
});

describe('partitionDetailEdges inter-org reconciliation', () => {
  const orgNode: GraphNodeRow = {
    fiscal_year: 'R7',
    node_id: 'D_SELF',
    node_type: 'organization',
    label: '立憲民主党神奈川県第18区総支部',
    party_name: '立憲',
    color: '#1565C0',
    x: 0,
    y: 0,
    size: 10,
    total_in: 10_750_000,
    total_out: 50_000,
    total_volume: 10_800_000,
    lod_tier: 1,
    org_category: '政党の支部',
    prefecture: '神奈川県',
    occupation: '',
    diet_member_id: '',
    house: '',
    source_pdf_name: 'self.pdf',
    source_pdf_url: 'https://example.com/self.pdf',
    has_report: 1,
  };

  it('merges bilateral rows into 1 row with matched, mismatch, self_only, and counterparty_only statuses', () => {
    const edges: GraphEdgeRow[] = [
      // Matched (750,000 == 750,000)
      { fiscal_year: 'R7', edge_id: 'e1', source_id: 'D_RENGO', target_id: 'D_SELF', edge_type: 'income', amount: 750_000, tx_count: 1, lod_tier: 1, category: '寄附', source_pdf_name: 'self.pdf', source_pdf_url: 'https://example.com/self.pdf' },
      { fiscal_year: 'R7', edge_id: 'e2', source_id: 'D_RENGO', target_id: 'D_SELF', edge_type: 'expense', amount: 750_000, tx_count: 1, lod_tier: 1, category: '交付金', source_pdf_name: 'rengo.pdf', source_pdf_url: 'https://example.com/rengo.pdf' },
      // Mismatch (10,000,000 vs 12,500,000)
      { fiscal_year: 'R7', edge_id: 'e3', source_id: 'D_HQ', target_id: 'D_SELF', edge_type: 'income', amount: 10_000_000, tx_count: 4, lod_tier: 1, category: '交付金', source_pdf_name: 'self.pdf', source_pdf_url: 'https://example.com/self.pdf' },
      { fiscal_year: 'R7', edge_id: 'e4', source_id: 'D_HQ', target_id: 'D_SELF', edge_type: 'expense', amount: 12_500_000, tx_count: 5, lod_tier: 1, category: '交付金', source_pdf_name: 'hq.pdf', source_pdf_url: 'https://example.com/hq.pdf' },
      // Self only outgoing
      { fiscal_year: 'R7', edge_id: 'e5', source_id: 'D_SELF', target_id: 'D_KOEN', edge_type: 'expense', amount: 50_000, tx_count: 1, lod_tier: 2, category: '寄附・交付金', source_pdf_name: 'self.pdf', source_pdf_url: 'https://example.com/self.pdf' },
      // Counterparty only incoming
      { fiscal_year: 'R7', edge_id: 'e6', source_id: 'D_OTHER', target_id: 'D_SELF', edge_type: 'expense', amount: 100_000, tx_count: 1, lod_tier: 2, category: '寄附', source_pdf_name: 'other.pdf', source_pdf_url: 'https://example.com/other.pdf' },
    ];

    const part = partitionDetailEdges(orgNode, edges);
    const inc = aggregateCounterpartyFlows(part.incoming, 'incoming');
    const out = aggregateCounterpartyFlows(part.outgoing, 'outgoing');

    expect(inc).toHaveLength(3);
    const rengo = inc.find((e) => e.source_id === 'D_RENGO');
    expect(rengo?.amount).toBe(750_000);
    expect(rengo?.reconcile_status).toBe('both_matched');
    expect(rengo?.counterparty_amount).toBe(750_000);
    expect(rengo?.counterparty_pdf_url).toBe('https://example.com/rengo.pdf');

    const hq = inc.find((e) => e.source_id === 'D_HQ');
    expect(hq?.amount).toBe(10_000_000);
    expect(hq?.reconcile_status).toBe('both_mismatch');
    expect(hq?.counterparty_amount).toBe(12_500_000);
    expect(hq?.counterparty_pdf_url).toBe('https://example.com/hq.pdf');

    const other = inc.find((e) => e.source_id === 'D_OTHER');
    expect(other?.reconcile_status).toBe('counterparty_only');
    expect(other?.counterparty_pdf_url).toBe('https://example.com/other.pdf');

    expect(out).toHaveLength(1);
    expect(out[0].reconcile_status).toBe('self_only');
  });
});
