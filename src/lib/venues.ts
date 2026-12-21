import type { DiningVenueItem } from '../types/graph';
import { formatYen, getPartyFormalName } from './format';

export type VenueSortKey = 'org_count' | 'total_amount';

export interface VenueFilterOptions {
  sortBy: VenueSortKey;
  prefecture: string;
  party: string;
  query: string;
}

export function buildGoogleMapsSearchUrl(
  venueName: string,
  address: string,
  prefecture: string
): string {
  const q = [venueName, address || prefecture].map((s) => (s || '').trim()).filter(Boolean).join(' ');
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
}

export function buildTabelogSearchUrl(venueName: string, prefecture: string): string {
  const q = [venueName, prefecture].map((s) => (s || '').trim()).filter(Boolean).join(' ');
  return `https://tabelog.com/rstLst/?sk=${encodeURIComponent(q)}`;
}

export function buildVenueShareText(
  venue: Pick<DiningVenueItem, 'venue_name' | 'prefecture' | 'org_count' | 'tx_count' | 'total_amount' | 'top_parties'>,
  rank: number,
  sortBy: VenueSortKey,
  fiscalYearLabel = '令和7年'
): string {
  const modeLabel = sortBy === 'org_count' ? '利用団体数' : '利用金額';
  const topParty = venue.top_parties?.[0]?.party ? getPartyFormalName(venue.top_parties[0].party) : '';
  const area = venue.prefecture ? `（${venue.prefecture}）` : '';
  const partyLine = topParty ? ` 主な利用政党: ${topParty}。` : '';
  return `【政治資金 ${fiscalYearLabel} 会合・飲食店 ${modeLabel}ランキング #${rank}】\n${venue.venue_name}${area}\n利用 ${venue.org_count}団体 / ${venue.tx_count}回 / 合計 ${formatYen(venue.total_amount)}${partyLine}\n#政治資金収支報告書 #政治資金見える化`;
}

export function buildXShareIntentUrl(text: string, url: string): string {
  const params = new URLSearchParams({ text, url });
  return `https://twitter.com/intent/tweet?${params.toString()}`;
}

export function filterAndSortVenues(
  venues: readonly DiningVenueItem[],
  opts: VenueFilterOptions
): DiningVenueItem[] {
  const q = (opts.query || '').trim().toLowerCase();
  const pref = (opts.prefecture || '').trim();
  const party = (opts.party || '').trim();

  const filtered = venues.filter((v) => {
    if (pref && pref !== 'all' && v.prefecture !== pref) return false;
    if (party && party !== 'all') {
      const hasParty =
        v.top_parties.some((p) => p.party === party) ||
        v.top_orgs.some((o) => o.party === party);
      if (!hasParty) return false;
    }
    if (q) {
      const matchName = v.venue_name.toLowerCase().includes(q);
      const matchAddr = (v.address || '').toLowerCase().includes(q);
      const matchOrg = v.top_orgs.some((o) => (o.org_name || '').toLowerCase().includes(q));
      if (!matchName && !matchAddr && !matchOrg) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    if (opts.sortBy === 'total_amount') {
      if (b.total_amount !== a.total_amount) return b.total_amount - a.total_amount;
      if (b.org_count !== a.org_count) return b.org_count - a.org_count;
    } else {
      if (b.org_count !== a.org_count) return b.org_count - a.org_count;
      if (b.total_amount !== a.total_amount) return b.total_amount - a.total_amount;
    }
    return a.venue_id.localeCompare(b.venue_id);
  });

  return filtered;
}
