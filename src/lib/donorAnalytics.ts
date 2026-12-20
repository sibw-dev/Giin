import type {
  DonorAnalyticsPayload,
  DonorMemberMeta,
  DonorRecord,
  PreaggDonorScopeBucket,
} from '../types/graph';

export type DonorScopeType = 'all' | 'party' | 'member';
export type DonorTypeFilter = 'all' | '個人' | '法人その他の団体' | '政治団体';
export type DonorMetricMode = 'count' | 'amount';
export type DonorPartyCompareSort = 'total_desc' | 'unique_desc' | 'avg_desc' | 'indiv_ratio_desc';

export const PREFECTURE_ORDER: readonly string[] = [
  '北海道', '青森県', '岩手県', '宮城県', '秋田県', '山形県', '福島県',
  '茨城県', '栃木県', '群馬県', '埼玉県', '千葉県', '東京都', '神奈川県',
  '新潟県', '富山県', '石川県', '福井県', '山梨県', '長野県', '岐阜県',
  '静岡県', '愛知県', '三重県', '滋賀県', '京都府', '大阪府', '兵庫県',
  '奈良県', '和歌山県', '鳥取県', '島根県', '岡山県', '広島県', '山口県',
  '徳島県', '香川県', '愛媛県', '高知県', '福岡県', '佐賀県', '長崎県',
  '熊本県', '大分県', '宮崎県', '鹿児島県', '沖縄県', '全国', '総務省', '海外', '日本国外', '不明',
];

export interface DonorRatioItem {
  name: string;
  count: number;
  amount: number;
  ratio: number;
  amountRatio: number;
  byParty: Record<string, number>;
  amountByParty: Record<string, number>;
}

export interface DonorAnalyticsResult {
  uniqueCount: number;
  totalAmount: number;
  avgAmount: number | null;
  orgCount?: number;
  memberCount: number;
  partyOrder: string[];
  partyOrderByAmount: string[];
  occupations: DonorRatioItem[];
  prefectures: DonorRatioItem[];
}

export interface DonorPartyTopItem {
  name: string;
  count: number;
  amount: number;
  value: number;
  ratio: number;
}

export interface DonorPartyComparisonItem {
  party: string;
  uniqueCount: number;
  totalAmount: number;
  avgAmount: number;
  orgCount?: number;
  memberCount: number;
  typeCounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
  typeAmounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
  typeRatios: Record<'個人' | '法人その他の団体' | '政治団体', number>;
  indivRatio: number;
  topOccupations: DonorPartyTopItem[];
  topPrefectures: DonorPartyTopItem[];
}

function buildMemberLookupMap(members?: readonly DonorMemberMeta[]): Record<string, DonorMemberMeta> {
  const map: Record<string, DonorMemberMeta> = {};
  if (!members) return map;
  for (const m of members) {
    if (m && m.id) {
      map[String(m.id)] = m;
    }
  }
  return map;
}

function normalizePrefectureLabel(pref: string | null | undefined): string {
  const trimmed = (pref || '').trim();
  if (!trimmed) return '不明';
  if (trimmed === '総務省') return '全国';
  return trimmed;
}

export function computeDonorAnalytics(
  donors: readonly DonorRecord[],
  scopeType: DonorScopeType = 'all',
  scopeValue = 'all',
  donorType: DonorTypeFilter = 'all',
  members?: readonly DonorMemberMeta[]
): DonorAnalyticsResult {
  const memberMap = buildMemberLookupMap(members);
  let uniqueCount = 0;
  let totalAmount = 0;
  const memberIdSet = new Set<string>();
  const occMap: Record<string, Omit<DonorRatioItem, 'ratio' | 'amountRatio'>> = {};
  const prefMap: Record<string, Omit<DonorRatioItem, 'ratio' | 'amountRatio'>> = {};
  const overallPartyCounts: Record<string, number> = {};
  const overallPartyAmounts: Record<string, number> = {};

  for (const d of donors) {
    if (!d) continue;
    const dType = d.t || '個人';
    if (donorType !== 'all' && dType !== donorType) continue;

    let matchedAmt = 0;
    const donorPartyAmt: Record<string, number> = {};
    for (const g of d.gifts || []) {
      if (!g) continue;
      const mid = String(g.mid || '');
      const mem = memberMap[mid];
      const partyName = (mem && mem.party) ? mem.party : (g.party || '');
      if (scopeType === 'party' && partyName !== scopeValue) continue;
      if (scopeType === 'member' && mid !== String(scopeValue)) continue;
      const amt = Number(g.amt) || 0;
      if (amt > 0) {
        matchedAmt += amt;
        if (mid) memberIdSet.add(mid);
        const pKey = partyName || '不明';
        donorPartyAmt[pKey] = (donorPartyAmt[pKey] || 0) + amt;
      }
    }

    if (matchedAmt <= 0) continue;

    const primaryPartyEntry = Object.entries(donorPartyAmt).sort(
      (a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0], 'ja')
    )[0];
    const primaryParty = primaryPartyEntry ? primaryPartyEntry[0] : '不明';

    uniqueCount += 1;
    totalAmount += matchedAmt;
    overallPartyCounts[primaryParty] = (overallPartyCounts[primaryParty] || 0) + 1;
    for (const [pKey, pAmt] of Object.entries(donorPartyAmt)) {
      overallPartyAmounts[pKey] = (overallPartyAmounts[pKey] || 0) + pAmt;
    }

    const occKey = d.o || (dType === '個人' ? 'その他・不明' : dType);
    if (!occMap[occKey]) occMap[occKey] = { name: occKey, count: 0, amount: 0, byParty: {}, amountByParty: {} };
    occMap[occKey].count += 1;
    occMap[occKey].amount += matchedAmt;
    occMap[occKey].byParty[primaryParty] = (occMap[occKey].byParty[primaryParty] || 0) + 1;
    for (const [pKey, pAmt] of Object.entries(donorPartyAmt)) {
      occMap[occKey].amountByParty[pKey] = (occMap[occKey].amountByParty[pKey] || 0) + pAmt;
    }

    const prefKey = normalizePrefectureLabel(d.p);
    if (!prefMap[prefKey]) prefMap[prefKey] = { name: prefKey, count: 0, amount: 0, byParty: {}, amountByParty: {} };
    prefMap[prefKey].count += 1;
    prefMap[prefKey].amount += matchedAmt;
    prefMap[prefKey].byParty[primaryParty] = (prefMap[prefKey].byParty[primaryParty] || 0) + 1;
    for (const [pKey, pAmt] of Object.entries(donorPartyAmt)) {
      prefMap[prefKey].amountByParty[pKey] = (prefMap[prefKey].amountByParty[pKey] || 0) + pAmt;
    }
  }

  const avgAmount = uniqueCount > 0 ? Math.round(totalAmount / uniqueCount) : null;
  const partyOrder = Object.entries(overallPartyCounts)
    .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0], 'ja'))
    .map(([p]) => p);
  const partyOrderByAmount = Object.entries(overallPartyAmounts)
    .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0], 'ja'))
    .map(([p]) => p);

  const toSortedRatioList = (
    rawMap: Record<string, Omit<DonorRatioItem, 'ratio' | 'amountRatio'>>,
    usePrefOrder: boolean
  ): DonorRatioItem[] =>
    Object.values(rawMap)
      .sort((a, b) => {
        if (b.count !== a.count) return b.count - a.count;
        if (b.amount !== a.amount) return b.amount - a.amount;
        if (usePrefOrder) {
          const ia = PREFECTURE_ORDER.indexOf(a.name);
          const ib = PREFECTURE_ORDER.indexOf(b.name);
          return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
        }
        return a.name.localeCompare(b.name, 'ja');
      })
      .map((item) => ({
        ...item,
        ratio: uniqueCount > 0 ? Math.round((item.count / uniqueCount) * 1000) / 10 : 0,
        amountRatio: totalAmount > 0 ? Math.round((item.amount / totalAmount) * 1000) / 10 : 0,
      }));

  return {
    uniqueCount,
    totalAmount,
    avgAmount,
    memberCount: memberIdSet.size,
    partyOrder,
    partyOrderByAmount,
    occupations: toSortedRatioList(occMap, false),
    prefectures: toSortedRatioList(prefMap, true),
  };
}

export function computeDonorPartyComparison(
  donors: readonly DonorRecord[],
  donorType: DonorTypeFilter = 'all',
  sortBy: DonorPartyCompareSort = 'total_desc',
  members?: readonly DonorMemberMeta[],
  metricMode: DonorMetricMode = 'count'
): DonorPartyComparisonItem[] {
  const memberMap = buildMemberLookupMap(members);
  const isAmount = metricMode === 'amount';

  interface Bucket {
    party: string;
    uniqueCount: number;
    totalAmount: number;
    memberIdSet: Set<string>;
    typeCounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
    typeAmounts: Record<'個人' | '法人その他の団体' | '政治団体', number>;
    occMap: Record<string, { count: number; amount: number }>;
    prefMap: Record<string, { count: number; amount: number }>;
  }

  const partyBuckets: Record<string, Bucket> = {};

  for (const d of donors) {
    if (!d) continue;
    const dType = d.t || '個人';
    if (donorType !== 'all' && dType !== donorType) continue;

    const perPartyAmount: Record<string, number> = {};
    const perPartyMembers: Record<string, Set<string>> = {};
    for (const g of d.gifts || []) {
      if (!g) continue;
      const mid = String(g.mid || '');
      const mem = memberMap[mid];
      const partyName = (mem && mem.party) ? mem.party : (g.party || '不明');
      const amt = Number(g.amt) || 0;
      if (!partyName || amt <= 0) continue;

      perPartyAmount[partyName] = (perPartyAmount[partyName] || 0) + amt;
      if (mid) {
        if (!perPartyMembers[partyName]) perPartyMembers[partyName] = new Set();
        perPartyMembers[partyName].add(mid);
      }
    }

    for (const [partyName, amt] of Object.entries(perPartyAmount)) {
      let bucket = partyBuckets[partyName];
      if (!bucket) {
        bucket = {
          party: partyName,
          uniqueCount: 0,
          totalAmount: 0,
          memberIdSet: new Set(),
          typeCounts: { 個人: 0, 法人その他の団体: 0, 政治団体: 0 },
          typeAmounts: { 個人: 0, 法人その他の団体: 0, 政治団体: 0 },
          occMap: {},
          prefMap: {},
        };
        partyBuckets[partyName] = bucket;
      }
      bucket.uniqueCount += 1;
      bucket.totalAmount += amt;
      if (perPartyMembers[partyName]) {
        perPartyMembers[partyName].forEach((mid) => bucket.memberIdSet.add(mid));
      }
      if (dType === '個人' || dType === '法人その他の団体' || dType === '政治団体') {
        bucket.typeCounts[dType] += 1;
        bucket.typeAmounts[dType] += amt;
      } else {
        bucket.typeCounts['法人その他の団体'] += 1;
        bucket.typeAmounts['法人その他の団体'] += amt;
      }

      const occKey = d.o || (dType === '個人' ? 'その他・不明' : dType);
      if (!bucket.occMap[occKey]) bucket.occMap[occKey] = { count: 0, amount: 0 };
      bucket.occMap[occKey].count += 1;
      bucket.occMap[occKey].amount += amt;

      const prefKey = normalizePrefectureLabel(d.p);
      if (!bucket.prefMap[prefKey]) bucket.prefMap[prefKey] = { count: 0, amount: 0 };
      bucket.prefMap[prefKey].count += 1;
      bucket.prefMap[prefKey].amount += amt;
    }
  }

  const rows: DonorPartyComparisonItem[] = Object.values(partyBuckets)
    .filter((b) => b.uniqueCount > 0)
    .map((b) => {
      const u = b.uniqueCount;
      const tot = b.totalAmount;
      const denom = isAmount ? tot : u;
      const avgAmount = Math.round(tot / u);
      const pct = (val: number) => (denom > 0 ? Math.round((val / denom) * 1000) / 10 : 0);
      const metricSrc = isAmount ? b.typeAmounts : b.typeCounts;
      const toTop3 = (rawMap: Record<string, { count: number; amount: number }>): DonorPartyTopItem[] =>
        Object.entries(rawMap)
          .map(([name, obj]) => ({
            name,
            count: obj.count,
            amount: obj.amount,
            value: isAmount ? obj.amount : obj.count,
            ratio: pct(isAmount ? obj.amount : obj.count),
          }))
          .sort((x, y) => (y.value - x.value) || (y.amount - x.amount) || x.name.localeCompare(y.name, 'ja'))
          .slice(0, 3);

      return {
        party: b.party,
        uniqueCount: u,
        totalAmount: tot,
        avgAmount,
        memberCount: b.memberIdSet.size,
        typeCounts: b.typeCounts,
        typeAmounts: b.typeAmounts,
        typeRatios: {
          個人: pct(metricSrc['個人']),
          法人その他の団体: pct(metricSrc['法人その他の団体']),
          政治団体: pct(metricSrc['政治団体']),
        },
        indivRatio: pct(metricSrc['個人']),
        topOccupations: toTop3(b.occMap),
        topPrefectures: toTop3(b.prefMap),
      };
    });

  rows.sort((a, b) => {
    if (sortBy === 'unique_desc') {
      return (b.uniqueCount - a.uniqueCount) || (b.totalAmount - a.totalAmount);
    }
    if (sortBy === 'avg_desc') {
      return (b.avgAmount - a.avgAmount) || (b.totalAmount - a.totalAmount);
    }
    if (sortBy === 'indiv_ratio_desc') {
      return (b.indivRatio - a.indivRatio) || (b.totalAmount - a.totalAmount);
    }
    return (b.totalAmount - a.totalAmount) || (b.uniqueCount - a.uniqueCount) || a.party.localeCompare(b.party, 'ja');
  });

  return rows;
}

const EMPTY_DONOR_RESULT: DonorAnalyticsResult = {
  uniqueCount: 0,
  totalAmount: 0,
  avgAmount: null,
  memberCount: 0,
  partyOrder: [],
  partyOrderByAmount: [],
  occupations: [],
  prefectures: [],
};

function hydratePreaggBucket(
  bucket: PreaggDonorScopeBucket | undefined,
  singleParty?: string
): DonorAnalyticsResult {
  if (!bucket || bucket.uniqueCount <= 0) {
    return EMPTY_DONOR_RESULT;
  }
  const mapList = (items: PreaggDonorScopeBucket['occupations']): DonorRatioItem[] =>
    items.map((it) => ({
      name: it.name,
      count: it.count,
      amount: it.amount,
      ratio: it.ratio,
      amountRatio: it.amountRatio,
      byParty: it.byParty ?? (singleParty ? { [singleParty]: it.count } : {}),
      amountByParty: it.amountByParty ?? (singleParty ? { [singleParty]: it.amount } : {}),
    }));

  const partyList = singleParty ? [singleParty] : [];
  return {
    uniqueCount: bucket.uniqueCount,
    totalAmount: bucket.totalAmount,
    avgAmount: bucket.avgAmount,
    orgCount: bucket.orgCount,
    memberCount: bucket.memberCount,
    partyOrder: bucket.partyOrder ?? partyList,
    partyOrderByAmount: bucket.partyOrderByAmount ?? partyList,
    occupations: mapList(bucket.occupations),
    prefectures: mapList(bucket.prefectures),
  };
}

export function selectPreaggDonorAnalytics(
  payload: DonorAnalyticsPayload,
  scopeType: DonorScopeType,
  scopeValue: string,
  donorType: DonorTypeFilter
): DonorAnalyticsResult {
  if (!payload.overall) {
    return computeDonorAnalytics(payload.donors || [], scopeType, scopeValue, donorType, payload.members);
  }
  if (scopeType === 'all') {
    return hydratePreaggBucket(payload.overall[donorType]);
  }
  if (scopeType === 'party') {
    return hydratePreaggBucket(payload.by_party?.[scopeValue]?.[donorType], scopeValue || '不明');
  }
  const memParty = payload.members.find((m) => String(m.id) === String(scopeValue))?.party || '不明';
  return hydratePreaggBucket(payload.by_member?.[scopeValue]?.[donorType], memParty);
}

export function selectPreaggPartyComparison(
  payload: DonorAnalyticsPayload,
  donorType: DonorTypeFilter,
  sortBy: DonorPartyCompareSort,
  metricMode: DonorMetricMode
): DonorPartyComparisonItem[] {
  if (!payload.party_comparison) {
    return computeDonorPartyComparison(payload.donors || [], donorType, sortBy, payload.members, metricMode);
  }
  const rawRows = payload.party_comparison[donorType] || [];
  const isAmount = metricMode === 'amount';
  const rows: DonorPartyComparisonItem[] = rawRows.map((b) => {
    const denom = isAmount ? b.totalAmount : b.uniqueCount;
    const pct = (val: number) => (denom > 0 ? Math.round((val / denom) * 1000) / 10 : 0);
    const metricSrc = isAmount ? b.typeAmounts : b.typeCounts;
    return {
      party: b.party,
      uniqueCount: b.uniqueCount,
      totalAmount: b.totalAmount,
      avgAmount: b.avgAmount,
      orgCount: b.orgCount,
      memberCount: b.memberCount,
      typeCounts: b.typeCounts,
      typeAmounts: b.typeAmounts,
      typeRatios: {
        個人: pct(metricSrc['個人']),
        法人その他の団体: pct(metricSrc['法人その他の団体']),
        政治団体: pct(metricSrc['政治団体']),
      },
      indivRatio: pct(metricSrc['個人']),
      topOccupations: isAmount ? b.topOccupationsByAmount : b.topOccupationsByCount,
      topPrefectures: isAmount ? b.topPrefecturesByAmount : b.topPrefecturesByCount,
    };
  });

  rows.sort((a, b) => {
    if (sortBy === 'unique_desc') {
      return (b.uniqueCount - a.uniqueCount) || (b.totalAmount - a.totalAmount);
    }
    if (sortBy === 'avg_desc') {
      return (b.avgAmount - a.avgAmount) || (b.totalAmount - a.totalAmount);
    }
    if (sortBy === 'indiv_ratio_desc') {
      return (b.indivRatio - a.indivRatio) || (b.totalAmount - a.totalAmount);
    }
    return (b.totalAmount - a.totalAmount) || (b.uniqueCount - a.uniqueCount) || a.party.localeCompare(b.party, 'ja');
  });

  return rows;
}
