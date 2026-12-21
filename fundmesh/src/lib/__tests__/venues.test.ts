import { describe, expect, it } from 'vitest';
import {
  buildGoogleMapsSearchUrl,
  buildTabelogSearchUrl,
  buildVenueShareText,
  buildXShareIntentUrl,
  filterAndSortVenues,
} from '../venues';
import type { DiningVenueItem } from '../../types/graph';

const SAMPLE_VENUES: DiningVenueItem[] = [
  {
    venue_id: 'V1',
    venue_name: '新橋亭',
    prefecture: '東京都',
    address: '東京都港区新橋2丁目4-2',
    lat: 35.667,
    lng: 139.757,
    org_count: 13,
    tx_count: 17,
    total_amount: 1640523,
    avg_amount: 96501,
    top_parties: [{ party: '自民', amount: 1200000 }],
    top_orgs: [{ org_id: 'D1', org_name: '団体A', party: '自民', amount: 1200000, tx_count: 10, pdf_url: '' }],
  },
  {
    venue_id: 'V2',
    venue_name: '割烹久木田',
    prefecture: '東京都',
    address: '東京都港区赤坂3丁目',
    lat: 35.675,
    lng: 139.736,
    org_count: 1,
    tx_count: 19,
    total_amount: 2768380,
    avg_amount: 145704,
    top_parties: [{ party: '立憲', amount: 2768380 }],
    top_orgs: [{ org_id: 'D2', org_name: '団体B', party: '立憲', amount: 2768380, tx_count: 19, pdf_url: '' }],
  },
  {
    venue_id: 'V3',
    venue_name: '大阪料亭サンプル',
    prefecture: '大阪府',
    address: '大阪府大阪市中央区',
    lat: 34.685,
    lng: 135.52,
    org_count: 4,
    tx_count: 6,
    total_amount: 800000,
    avg_amount: 133333,
    top_parties: [{ party: '維新', amount: 800000 }],
    top_orgs: [{ org_id: 'D3', org_name: '維新大阪支部', party: '維新', amount: 800000, tx_count: 6, pdf_url: '' }],
  },
];

describe('dining venues helpers', () => {
  it('builds Google Maps, Tabelog, and X share URLs properly', () => {
    expect(buildGoogleMapsSearchUrl('新橋亭', '東京都港区新橋2丁目4-2', '東京都')).toContain(
      'https://www.google.com/maps/search/?api=1&query='
    );
    expect(buildTabelogSearchUrl('新橋亭', '東京都')).toContain('https://tabelog.com/rstLst/?sk=');
    const text = buildVenueShareText(SAMPLE_VENUES[0], 1, 'org_count', '令和7年');
    expect(text).toContain('新橋亭');
    expect(text).toContain('#1');
    expect(text).toContain('自由民主党');
    const intent = buildXShareIntentUrl(text, 'https://fundmesh.sibw.dev/venues?venue=V1');
    expect(intent).toContain('https://twitter.com/intent/tweet?');
    expect(intent).toContain(encodeURIComponent('https://fundmesh.sibw.dev/venues?venue=V1'));
  });

  it('filters and sorts venues by org_count and total_amount', () => {
    const byOrgs = filterAndSortVenues(SAMPLE_VENUES, { sortBy: 'org_count', prefecture: 'all', party: 'all', query: '' });
    expect(byOrgs.map((v) => v.venue_id)).toEqual(['V1', 'V3', 'V2']);

    const byAmt = filterAndSortVenues(SAMPLE_VENUES, { sortBy: 'total_amount', prefecture: 'all', party: 'all', query: '' });
    expect(byAmt.map((v) => v.venue_id)).toEqual(['V2', 'V1', 'V3']);

    const osaka = filterAndSortVenues(SAMPLE_VENUES, { sortBy: 'org_count', prefecture: '大阪府', party: 'all', query: '' });
    expect(osaka.map((v) => v.venue_id)).toEqual(['V3']);

    const rikken = filterAndSortVenues(SAMPLE_VENUES, { sortBy: 'org_count', prefecture: 'all', party: '立憲', query: '' });
    expect(rikken.map((v) => v.venue_id)).toEqual(['V2']);

    const q = filterAndSortVenues(SAMPLE_VENUES, { sortBy: 'org_count', prefecture: 'all', party: 'all', query: '久木田' });
    expect(q.map((v) => v.venue_id)).toEqual(['V2']);
  });
});
