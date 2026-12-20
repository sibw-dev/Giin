import { describe, expect, it } from 'vitest';
import type { DonorMemberMeta, DonorRecord } from '../../types/graph';
import { computeDonorAnalytics, computeDonorPartyComparison } from '../donorAnalytics';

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
});
