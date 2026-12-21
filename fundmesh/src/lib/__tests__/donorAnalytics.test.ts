import { describe, expect, it } from 'vitest';
import type { DonorAnalyticsPayload, DonorMemberMeta, DonorRecord } from '../../types/graph';
import {
  computeDonorAnalytics,
  computeDonorPartyComparison,
  selectPreaggDonorAnalytics,
  selectPreaggPartyComparison,
} from '../donorAnalytics';

const MEMBERS: DonorMemberMeta[] = [
  { id: '001', node_id: 'M1', name: '議員A', party: '自民', house: '衆議院' },
  { id: '002', node_id: 'M2', name: '議員B', party: '立憲', house: '衆議院' },
];

const DONORS: DonorRecord[] = [
  {
    k: 'P1',
    t: '個人',
    p: '東京都',
    o: '会社役員',
    total: 300_000,
    gifts: [
      { mid: '001', party: '自民', amt: 200_000, cnt: 1 },
      { mid: '002', party: '立憲', amt: 100_000, cnt: 1 },
    ],
  },
  {
    k: 'U1',
    t: '法人その他の団体',
    p: '大阪府',
    o: '法人その他の団体',
    total: 500_000,
    gifts: [{ mid: '002', party: '立憲', amt: 500_000, cnt: 1 }],
  },
  {
    k: 'D1',
    t: '政治団体',
    p: '東京都',
    o: '政治団体',
    total: 1_000_000,
    gifts: [{ mid: '001', party: '自民', amt: 1_000_000, cnt: 2 }],
  },
];

describe('donorAnalytics', () => {
  it('computes overall analytics across all scopes and types', () => {
    const res = computeDonorAnalytics(DONORS, 'all', 'all', 'all', MEMBERS);
    expect(res.uniqueCount).toBe(3);
    expect(res.totalAmount).toBe(1_800_000);
    expect(res.avgAmount).toBe(600_000);
    expect(res.memberCount).toBe(2);
    expect(res.partyOrder).toEqual(['自民', '立憲']);
    expect(res.prefectures[0].name).toBe('東京都');
    expect(res.prefectures[0].count).toBe(2);
  });

  it('filters by party, member, and donor type accurately', () => {
    const partyRes = computeDonorAnalytics(DONORS, 'party', '立憲', 'all', MEMBERS);
    expect(partyRes.uniqueCount).toBe(2);
    expect(partyRes.totalAmount).toBe(600_000);

    const memberRes = computeDonorAnalytics(DONORS, 'member', '001', '個人', MEMBERS);
    expect(memberRes.uniqueCount).toBe(1);
    expect(memberRes.totalAmount).toBe(200_000);
    expect(memberRes.occupations[0].name).toBe('会社役員');
  });

  it('compares and sorts parties in both count and amount modes', () => {
    const byTotal = computeDonorPartyComparison(DONORS, 'all', 'total_desc', MEMBERS, 'amount');
    expect(byTotal.map((r) => r.party)).toEqual(['自民', '立憲']);
    expect(byTotal[0].typeRatios['政治団体']).toBeCloseTo(83.3, 1);

    const byIndiv = computeDonorPartyComparison(DONORS, 'all', 'indiv_ratio_desc', MEMBERS, 'count');
    expect(byIndiv[0].party).toBe('自民');
    expect(byIndiv[0].indivRatio).toBe(50);

    const byAvg = computeDonorPartyComparison(DONORS, 'all', 'avg_desc', MEMBERS, 'count');
    expect(byAvg[0].party).toBe('自民');
    expect(byAvg[0].avgAmount).toBe(600_000);
  });

  it('selects pre-aggregated donor analytics and hydrates single-party breakdown', () => {
    const payload: DonorAnalyticsPayload = {
      schema_version: 'preagg-v1',
      fiscal_year: 'R7',
      fiscal_year_label: '令和7年',
      anonymize_individuals: true,
      donor_count: 1,
      gift_row_count: 1,
      privacy_note: 'test',
      parties: [{ name: '自民', official_name: '自由民主党', node_id: 'D1', color: '#D32F2F' }],
      members: MEMBERS,
      overall: {
        all: {
          uniqueCount: 1,
          totalAmount: 200_000,
          avgAmount: 200_000,
          memberCount: 1,
          partyOrder: ['自民'],
          partyOrderByAmount: ['自民'],
          occupations: [{ name: '会社役員', count: 1, amount: 200_000, ratio: 100, amountRatio: 100, byParty: { 自民: 1 }, amountByParty: { 自民: 200_000 } }],
          prefectures: [{ name: '東京都', count: 1, amount: 200_000, ratio: 100, amountRatio: 100, byParty: { 自民: 1 }, amountByParty: { 自民: 200_000 } }],
        },
      },
      by_party: {
        自民: {
          all: {
            uniqueCount: 1,
            totalAmount: 200_000,
            avgAmount: 200_000,
            memberCount: 1,
            occupations: [{ name: '会社役員', count: 1, amount: 200_000, ratio: 100, amountRatio: 100 }],
            prefectures: [{ name: '東京都', count: 1, amount: 200_000, ratio: 100, amountRatio: 100 }],
          },
        },
      },
      by_member: {
        '001': {
          all: {
            uniqueCount: 1,
            totalAmount: 200_000,
            avgAmount: 200_000,
            memberCount: 1,
            occupations: [{ name: '会社役員', count: 1, amount: 200_000, ratio: 100, amountRatio: 100 }],
            prefectures: [{ name: '東京都', count: 1, amount: 200_000, ratio: 100, amountRatio: 100 }],
          },
        },
      },
      party_comparison: {
        all: [
          {
            party: '自民',
            uniqueCount: 1,
            totalAmount: 200_000,
            avgAmount: 200_000,
            memberCount: 1,
            typeCounts: { 個人: 1, 法人その他の団体: 0, 政治団体: 0 },
            typeAmounts: { 個人: 200_000, 法人その他の団体: 0, 政治団体: 0 },
            topOccupationsByCount: [{ name: '会社役員', count: 1, amount: 200_000, value: 1, ratio: 100 }],
            topOccupationsByAmount: [{ name: '会社役員', count: 1, amount: 200_000, value: 200_000, ratio: 100 }],
            topPrefecturesByCount: [{ name: '東京都', count: 1, amount: 200_000, value: 1, ratio: 100 }],
            topPrefecturesByAmount: [{ name: '東京都', count: 1, amount: 200_000, value: 200_000, ratio: 100 }],
          },
        ],
      },
    };

    const memRes = selectPreaggDonorAnalytics(payload, 'member', '001', 'all');
    expect(memRes.uniqueCount).toBe(1);
    expect(memRes.occupations[0].byParty).toEqual({ 自民: 1 });
    expect(memRes.partyOrder).toEqual(['自民']);

    const emptyRes = selectPreaggDonorAnalytics(payload, 'member', '999', 'all');
    expect(emptyRes.uniqueCount).toBe(0);

    const pc = selectPreaggPartyComparison(payload, 'all', 'indiv_ratio_desc', 'amount');
    expect(pc).toHaveLength(1);
    expect(pc[0].indivRatio).toBe(100);
  });

  it('maps empty individual occupation to 不明 separately from その他', () => {
    const sample: DonorRecord[] = [
      { k: 'P_EMPTY', t: '個人', p: '東京都', o: '', total: 10_000, gifts: [{ mid: '001', party: '自民', amt: 10_000, cnt: 1 }] },
      { k: 'P_OTHER', t: '個人', p: '東京都', o: 'その他', total: 20_000, gifts: [{ mid: '001', party: '自民', amt: 20_000, cnt: 1 }] },
    ];
    const res = computeDonorAnalytics(sample, 'all', 'all', '個人', MEMBERS);
    expect(res.occupations.map((o) => [o.name, o.count, o.amount])).toEqual([
      ['その他', 1, 20_000],
      ['不明', 1, 10_000],
    ]);
  });
});
