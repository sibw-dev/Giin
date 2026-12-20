import { describe, expect, it } from 'vitest';
import {
  aggregateFlowsByParty,
  UNAFFILIATED_PARTY_COLOR,
  UNAFFILIATED_PARTY_KEY,
  UNAFFILIATED_PARTY_LABEL,
} from '../api';
import type { GraphEdgeRow, GraphNodeRow } from '../../types/graph';

function makeNode(overrides: Partial<GraphNodeRow> & Pick<GraphNodeRow, 'node_id'>): GraphNodeRow {
  return {
    fiscal_year: 'R7',
    node_type: 'organization',
    label: overrides.node_id,
    party_name: '',
    color: '#64748B',
    x: 0,
    y: 0,
    size: 5,
    total_in: 0,
    total_out: 0,
    total_volume: 0,
    lod_tier: 1,
    org_category: '政党の支部',
    prefecture: '東京都',
    occupation: '',
    diet_member_id: '',
    house: '',
    source_pdf_name: '',
    source_pdf_url: '',
    ...overrides,
  };
}

function makeEdge(overrides: Partial<GraphEdgeRow> & Pick<GraphEdgeRow, 'edge_id' | 'source_id' | 'target_id' | 'amount'>): GraphEdgeRow {
  return {
    fiscal_year: 'R7',
    edge_type: 'income',
    tx_count: 1,
    lod_tier: 1,
    category: '',
    source_pdf_name: '',
    source_pdf_url: '',
    ...overrides,
  };
}

describe('aggregateFlowsByParty', () => {
  it('returns empty array for empty edges', () => {
    expect(aggregateFlowsByParty([], 'incoming', () => undefined)).toEqual([]);
    expect(aggregateFlowsByParty([], 'outgoing', () => undefined)).toEqual([]);
  });

  it('groups incoming edges by party with formal names, sums to 100%, and pins unaffiliated last even when largest', () => {
    const nodes = new Map<string, GraphNodeRow>([
      ['org_ldp_1', makeNode({ node_id: 'org_ldp_1', party_name: '自民', color: '#E11D48' })],
      ['org_ldp_2', makeNode({ node_id: 'org_ldp_2', party_name: '自民', color: '#E11D48' })],
      ['org_cdp_1', makeNode({ node_id: 'org_cdp_1', party_name: '立憲', color: '#2563EB' })],
      ['org_none_1', makeNode({ node_id: 'org_none_1', party_name: '', color: '#94A3B8' })],
      ['org_ind_1', makeNode({ node_id: 'org_ind_1', party_name: '無所属', color: '#64748B' })],
    ]);
    const edges: GraphEdgeRow[] = [
      makeEdge({ edge_id: 'e1', source_id: 'org_ldp_1', target_id: 'corp_1', amount: 300 }),
      makeEdge({ edge_id: 'e2', source_id: 'org_ldp_2', target_id: 'corp_1', amount: 100 }),
      makeEdge({ edge_id: 'e3', source_id: 'org_cdp_1', target_id: 'corp_1', amount: 100 }),
      makeEdge({ edge_id: 'e4', source_id: 'org_none_1', target_id: 'corp_1', amount: 300 }),
      makeEdge({ edge_id: 'e5', source_id: 'org_ind_1', target_id: 'corp_1', amount: 200 }),
    ];

    const res = aggregateFlowsByParty(edges, 'incoming', (id) => nodes.get(id));
    expect(res.map((r) => r.partyKey)).toEqual(['自民', '立憲', UNAFFILIATED_PARTY_KEY]);
    expect(res[0]).toMatchObject({
      partyName: '自由民主党',
      color: '#E11D48',
      amount: 400,
      orgCount: 2,
      isUnaffiliated: false,
    });
    expect(res[0].ratio).toBeCloseTo(40.0, 5);
    expect(res[1]).toMatchObject({
      partyName: '立憲民主党',
      color: '#2563EB',
      amount: 100,
      orgCount: 1,
      isUnaffiliated: false,
    });
    expect(res[1].ratio).toBeCloseTo(10.0, 5);
    expect(res[2]).toMatchObject({
      partyName: UNAFFILIATED_PARTY_LABEL,
      color: UNAFFILIATED_PARTY_COLOR,
      amount: 500,
      orgCount: 2,
      isUnaffiliated: true,
    });
    expect(res[2].ratio).toBeCloseTo(50.0, 5);
    const totalRatio = res.reduce((acc, r) => acc + r.ratio, 0);
    expect(totalRatio).toBeCloseTo(100.0, 5);
  });

  it('groups outgoing edges by target party and treats missing peer nodes as unaffiliated', () => {
    const nodes = new Map<string, GraphNodeRow>([
      ['party_ishin', makeNode({ node_id: 'party_ishin', node_type: 'party', org_category: '政党', is_party_hq: 1, has_report: 1, party_name: '維新', color: '#10B981' })],
      ['org_ishin', makeNode({ node_id: 'org_ishin', party_name: '維新', color: '#14B8A6' })],
      ['org_komei', makeNode({ node_id: 'org_komei', party_name: '公明', color: '#F59E0B' })],
    ]);
    const edges: GraphEdgeRow[] = [
      makeEdge({ edge_id: 'o1', source_id: 'corp_1', target_id: 'org_ishin', edge_type: 'expense', amount: 250 }),
      makeEdge({ edge_id: 'o2', source_id: 'corp_1', target_id: 'party_ishin', edge_type: 'expense', amount: 250 }),
      makeEdge({ edge_id: 'o3', source_id: 'corp_1', target_id: 'org_komei', edge_type: 'expense', amount: 300 }),
      makeEdge({ edge_id: 'o4', source_id: 'corp_1', target_id: 'unknown_node', edge_type: 'expense', amount: 200 }),
    ];

    const res = aggregateFlowsByParty(edges, 'outgoing', (id) => nodes.get(id));
    expect(res.map((r) => r.partyKey)).toEqual(['維新', '公明', UNAFFILIATED_PARTY_KEY]);
    expect(res[0]).toMatchObject({
      partyName: '日本維新の会',
      color: '#10B981', // Prefers party node's own color
      amount: 500,
      orgCount: 2,
    });
    expect(res[0].ratio).toBeCloseTo(50.0, 5);
    expect(res[1]).toMatchObject({ partyName: '公明党', amount: 300, orgCount: 1 });
    expect(res[1].ratio).toBeCloseTo(30.0, 5);
    expect(res[2]).toMatchObject({
      partyName: UNAFFILIATED_PARTY_LABEL,
      amount: 200,
      orgCount: 1,
      isUnaffiliated: true,
    });
    expect(res[2].ratio).toBeCloseTo(20.0, 5);
  });
});
