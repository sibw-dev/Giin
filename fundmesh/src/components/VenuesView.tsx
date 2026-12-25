import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AdvancedMarker,
  APIProvider,
  InfoWindow,
  Map as GoogleMap,
  Pin,
  useMap,
  useMapsLibrary,
} from '@vis.gl/react-google-maps';
import { MarkerClusterer } from '@googlemaps/markerclusterer';
import {
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  MapPin,
  Search,
  Share2,
  Sun,
  Moon,
  Users,
  UtensilsCrossed,
  Wallet,
} from 'lucide-react';
import type {
  AppRoute,
  DiningVenueItem,
  DiningVenuesPayload,
  MetaYear,
  ThemeMode,
} from '../types/graph';
import { fetchDiningVenues } from '../lib/api';
import { formatYen, formatYenCompact, getPartyFormalName, isSafeHttpUrl } from '../lib/format';
import {
  buildGoogleMapsSearchUrl,
  buildVenueShareText,
  buildXShareIntentUrl,
  filterAndSortVenues,
  type VenueSortKey,
} from '../lib/venues';
import { RouteNav } from './RouteNav';
import { HEADER_BRAND_TITLE, useHeaderCollapsed } from '../lib/useHeaderCollapsed';

interface VenuesViewProps {
  years: MetaYear[];
  fiscalYear: string;
  theme: ThemeMode;
  onChangeYear: (year: string) => void;
  onToggleTheme: () => void;
  onNavigate: (route: AppRoute, search?: string) => void;
  onOpenNodeInFlow: (nodeId: string) => void;
}

const DEFAULT_CENTER = { lat: 35.675, lng: 139.738 }; // 赤坂・永田町エリア

const MapViewportFitter: React.FC<{
  venues: DiningVenueItem[];
  selected: DiningVenueItem | null;
}> = ({ venues, selected }) => {
  const map = useMap();
  const selectedRef = useRef<DiningVenueItem | null>(selected);
  selectedRef.current = selected;

  // 初期表示・絞り込み変更（venues 変化）時のみ fitBounds を実行（選択中はスキップ）
  useEffect(() => {
    if (!map) return;
    if (selectedRef.current && selectedRef.current.lat != null && selectedRef.current.lng != null) {
      return;
    }
    const pts = venues.filter((v) => v.lat != null && v.lng != null);
    if (pts.length === 0) return;
    if (pts.length === 1) {
      map.panTo({ lat: pts[0].lat!, lng: pts[0].lng! });
      map.setZoom(15);
      return;
    }
    let minLat = 90;
    let maxLat = -90;
    let minLng = 180;
    let maxLng = -180;
    for (const p of pts) {
      if (p.lat! < minLat) minLat = p.lat!;
      if (p.lat! > maxLat) maxLat = p.lat!;
      if (p.lng! < minLng) minLng = p.lng!;
      if (p.lng! > maxLng) maxLng = p.lng!;
    }
    map.fitBounds({ south: minLat, west: minLng, north: maxLat, east: maxLng }, 48);
  }, [map, venues]);

  // 店舗選択時のみパン＆ズーム（選択解除・×閉じ時は現在のズーム・中心位置を維持）
  useEffect(() => {
    if (!map) return;
    if (!selected || selected.lat == null || selected.lng == null) return;
    map.panTo({ lat: selected.lat, lng: selected.lng });
    if ((map.getZoom() ?? 10) < 15) {
      map.setZoom(15);
    }
  }, [map, selected]);

  return null;
};

const ClusteredVenueMarkers: React.FC<{
  venues: DiningVenueItem[];
  onSelectVenue: (venueId: string) => void;
}> = ({ venues, onSelectVenue }) => {
  const map = useMap();
  const markerLib = useMapsLibrary('marker');
  const onSelectRef = useRef(onSelectVenue);
  onSelectRef.current = onSelectVenue;

  useEffect(() => {
    if (!map || !markerLib || venues.length === 0) return;

    const markers = venues.map((v) => {
      const pin = new markerLib.PinElement({
        background: '#ef4444',
        borderColor: '#7f1d1d',
        glyphColor: '#ffffff',
        scale: 0.9,
      });
      const marker = new markerLib.AdvancedMarkerElement({
        position: { lat: v.lat!, lng: v.lng! },
        title: v.venue_name,
        content: pin.element,
      });
      marker.addListener('gmp-click', () => {
        onSelectRef.current(v.venue_id);
      });
      return marker;
    });

    const clusterer = new MarkerClusterer({ map, markers });
    return () => {
      clusterer.clearMarkers();
      const overlay = clusterer as unknown as { setMap?: (m: null) => void };
      if (typeof overlay.setMap === 'function') {
        overlay.setMap(null);
      } else {
        clusterer.onRemove();
      }
      for (const m of markers) {
        m.map = null;
      }
    };
  }, [map, markerLib, venues]);

  return null;
};

export const VenuesView: React.FC<VenuesViewProps> = ({
  years,
  fiscalYear,
  theme,
  onChangeYear,
  onToggleTheme,
  onNavigate,
  onOpenNodeInFlow,
}) => {
  const apiKey = (import.meta.env.VITE_GOOGLE_MAPS_API_KEY as string | undefined)?.trim() || '';
  const [payload, setPayload] = useState<DiningVenuesPayload | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [sortBy, setSortBy] = useState<VenueSortKey>('org_count');
  const [prefFilter, setPrefFilter] = useState<string>('all');
  const [partyFilter, setPartyFilter] = useState<string>('all');
  const [query, setQuery] = useState<string>('');
  const [selectedId, setSelectedId] = useState<string | null>(() => {
    if (typeof window === 'undefined') return null;
    return new URLSearchParams(window.location.search).get('venue') || null;
  });
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [limit, setLimit] = useState<number>(50);
  const [headerCollapsed, setHeaderCollapsed] = useHeaderCollapsed();

  useEffect(() => {
    const controller = new AbortController();
    setIsLoading(true);
    setErrorMsg(null);
    fetchDiningVenues(fiscalYear, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setPayload(data);
        setIsLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setErrorMsg(err instanceof Error ? err.message : 'データの読み込みに失敗しました');
        setIsLoading(false);
      });
    return () => controller.abort();
  }, [fiscalYear]);

  const filtered = useMemo(() => {
    if (!payload) return [];
    return filterAndSortVenues(payload.venues, {
      sortBy,
      prefecture: prefFilter,
      party: partyFilter,
      query,
    });
  }, [payload, sortBy, prefFilter, partyFilter, query]);

  const selectedVenue = useMemo(() => {
    if (!selectedId) return null;
    return filtered.find((v) => v.venue_id === selectedId) ?? null;
  }, [filtered, selectedId]);

  const selectedRank = useMemo(() => {
    if (!selectedVenue) return 1;
    const idx = filtered.findIndex((v) => v.venue_id === selectedVenue.venue_id);
    return idx >= 0 ? idx + 1 : 1;
  }, [filtered, selectedVenue]);

  const mappableVenues = useMemo(
    () => filtered.filter((v) => v.lat != null && v.lng != null),
    [filtered]
  );

  const updateVenueQueryParam = useCallback((venueId: string | null) => {
    if (typeof window === 'undefined') return;
    const url = new URL(window.location.href);
    if (venueId) {
      url.searchParams.set('venue', venueId);
    } else {
      url.searchParams.delete('venue');
    }
    window.history.replaceState(null, '', `${url.pathname}${url.search}`);
  }, []);

  const selectedIdRef = useRef<string | null>(selectedId);
  selectedIdRef.current = selectedId;

  const handleSelectVenue = useCallback(
    (venueId: string) => {
      const nextId = selectedIdRef.current === venueId ? null : venueId;
      setSelectedId(nextId);
      updateVenueQueryParam(nextId);
    },
    [updateVenueQueryParam]
  );

  const getVenueShareUrl = (venueId: string) => {
    if (typeof window === 'undefined') return `https://fundmesh.sibw.dev/venues?venue=${venueId}`;
    return `${window.location.origin}/venues?venue=${encodeURIComponent(venueId)}`;
  };

  const handleCopyUrl = async (venueId: string) => {
    const shareUrl = getVenueShareUrl(venueId);
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedId(venueId);
      window.setTimeout(() => setCopiedId((prev) => (prev === venueId ? null : prev)), 2000);
    } catch {
      // Clipboard blocked in headless/http contexts; ignore silently
    }
  };

  const partyColors = payload?.party_colors || {};

  return (
    <div
      className="w-screen h-screen overflow-y-auto overflow-x-hidden"
      style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--text-primary)' }}
    >
      {/* Top Bar */}
      <header className="sticky top-0 z-30 glass-panel border-b px-4 py-2.5 shadow-sm">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          {headerCollapsed ? (
            <div className="w-full flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <div className="w-7 h-7 rounded-lg bg-amber-600 text-white flex items-center justify-center shadow shrink-0">
                  <UtensilsCrossed className="w-4 h-4" />
                </div>
                <span className="font-bold text-sm leading-tight truncate">
                  {HEADER_BRAND_TITLE}
                </span>
              </div>
              <button
                id="toggle-header-collapse"
                type="button"
                onClick={() => setHeaderCollapsed(false)}
                aria-label="メニューを開く"
                aria-expanded={false}
                title="メニューを開く"
                className="p-1.5 rounded-lg border hover:bg-slate-500/15 cursor-pointer shrink-0"
                style={{ borderColor: 'var(--border-color)' }}
              >
                <ChevronDown className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 w-full sm:w-auto min-w-0">
                <div className="flex items-center justify-between gap-2 w-full sm:w-auto">
                  <div className="flex items-center gap-2 min-w-0">
                    <div className="w-8 h-8 rounded-lg bg-amber-600 text-white flex items-center justify-center shadow shrink-0">
                      <UtensilsCrossed className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="font-bold text-sm leading-tight truncate">{HEADER_BRAND_TITLE}</div>
                      <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                        飲食店ランキング＆マップ
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setHeaderCollapsed(true)}
                    aria-label="メニューをたたむ"
                    aria-expanded={true}
                    title="メニューをたたむ"
                    className="sm:hidden p-1.5 rounded-lg border hover:bg-slate-500/15 cursor-pointer shrink-0"
                    style={{ borderColor: 'var(--border-color)' }}
                  >
                    <ChevronUp className="w-4 h-4" />
                  </button>
                </div>
                <RouteNav activeRoute="venues" onNavigate={onNavigate} />
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={fiscalYear}
                  onChange={(e) => onChangeYear(e.target.value)}
                  aria-label="対象年度"
                  className="px-2.5 py-1.5 rounded-lg border text-xs outline-none cursor-pointer"
                  style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
                >
                  {years.length > 0 ? (
                    years.map((y) => (
                      <option key={y.fiscal_year} value={y.fiscal_year}>
                        {y.label}
                      </option>
                    ))
                  ) : (
                    <option value="R7">令和7年</option>
                  )}
                </select>
                <button
                  type="button"
                  onClick={onToggleTheme}
                  aria-label="テーマ切替"
                  className="p-2 rounded-lg border hover:bg-slate-500/15 cursor-pointer"
                  style={{ borderColor: 'var(--border-color)' }}
                >
                  {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
                </button>
                <button
                  id="toggle-header-collapse"
                  type="button"
                  onClick={() => setHeaderCollapsed(true)}
                  aria-label="メニューをたたむ"
                  aria-expanded={true}
                  title="メニューをたたむ"
                  className="hidden sm:inline-flex p-1.5 rounded-lg border hover:bg-slate-500/15 cursor-pointer"
                  style={{ borderColor: 'var(--border-color)' }}
                >
                  <ChevronUp className="w-4 h-4" />
                </button>
              </div>
            </>
          )}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-5 pb-10 space-y-4">
        {/* Heading */}
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight flex items-center gap-2">
              <UtensilsCrossed className="w-5 h-5 text-amber-500" />
              会合費・飲食費のよく使われる飲食店
            </h1>
            <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
              {payload?.fiscal_year_label || '令和7年'} 政治資金収支報告書で「会合・会食・懇親・懇談・飲食・食事・昼食・夕食」として記載された支出先から、ホテル・会議室・ケータリング等を除外した飲食店のみを集計しています。
            </p>
          </div>
          {payload?.generated_at && (
            <span
              className="text-[11px] px-2.5 py-1 rounded-full border"
              style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
            >
              集計日時: {payload.generated_at}
            </span>
          )}
        </div>

        {/* KPI Cards */}
        {payload && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="glass-panel rounded-xl p-3.5 border" style={{ borderColor: 'var(--border-color)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>抽出飲食店数</div>
              <div className="text-2xl font-bold font-mono mt-1">{payload.summary.venue_count.toLocaleString()}<span className="text-xs font-normal ml-1">店</span></div>
            </div>
            <div className="glass-panel rounded-xl p-3.5 border" style={{ borderColor: 'var(--border-color)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>地図プロット済</div>
              <div className="text-2xl font-bold font-mono mt-1 text-emerald-400">{payload.summary.geocoded_count.toLocaleString()}<span className="text-xs font-normal ml-1">店</span></div>
            </div>
            <div className="glass-panel rounded-xl p-3.5 border" style={{ borderColor: 'var(--border-color)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>対象支出総額</div>
              <div className="text-2xl font-bold font-mono mt-1">{formatYenCompact(payload.summary.total_amount)}</div>
            </div>
            <div className="glass-panel rounded-xl p-3.5 border" style={{ borderColor: 'var(--border-color)' }}>
              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>対象明細件数</div>
              <div className="text-2xl font-bold font-mono mt-1">{payload.summary.total_tx_count.toLocaleString()}<span className="text-xs font-normal ml-1">回</span></div>
            </div>
          </div>
        )}

        {/* Controls */}
        <div className="glass-panel rounded-xl p-3 border flex flex-wrap items-center gap-2.5" style={{ borderColor: 'var(--border-color)' }}>
          <div className="inline-flex rounded-lg border overflow-hidden text-xs font-medium" style={{ borderColor: 'var(--border-color)' }}>
            <button
              id="venues-sort-orgs"
              type="button"
              onClick={() => setSortBy('org_count')}
              className={`px-3 py-1.5 inline-flex items-center gap-1.5 cursor-pointer ${
                sortBy === 'org_count' ? 'bg-amber-600 text-white' : 'hover:bg-slate-500/15'
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              利用団体数順
            </button>
            <button
              id="venues-sort-amount"
              type="button"
              onClick={() => setSortBy('total_amount')}
              className={`px-3 py-1.5 inline-flex items-center gap-1.5 cursor-pointer ${
                sortBy === 'total_amount' ? 'bg-amber-600 text-white' : 'hover:bg-slate-500/15'
              }`}
            >
              <Wallet className="w-3.5 h-3.5" />
              利用金額順
            </button>
          </div>

          <select
            aria-label="都道府県で絞り込み"
            value={prefFilter}
            onChange={(e) => { setPrefFilter(e.target.value); setLimit(50); }}
            className="px-2.5 py-1.5 rounded-lg border text-xs outline-none cursor-pointer"
            style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
          >
            <option value="all">すべての都道府県</option>
            {(payload?.prefectures || []).map((p) => (
              <option key={p} value={p}>{p}</option>
            ))}
          </select>

          <select
            aria-label="政党で絞り込み"
            value={partyFilter}
            onChange={(e) => { setPartyFilter(e.target.value); setLimit(50); }}
            className="px-2.5 py-1.5 rounded-lg border text-xs outline-none cursor-pointer"
            style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
          >
            <option value="all">すべての政党</option>
            {(payload?.parties || []).map((p) => (
              <option key={p} value={p}>{getPartyFormalName(p)}</option>
            ))}
          </select>

          <div className="relative flex-1 min-w-[180px]">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 opacity-60 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => { setQuery(e.target.value); setLimit(50); }}
              placeholder="店名・住所・政治団体名で検索..."
              className="w-full pl-8 pr-3 py-1.5 rounded-lg border text-xs outline-none"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            />
          </div>

          <span className="text-[11px] ml-auto" style={{ color: 'var(--text-secondary)' }}>
            表示: <strong className="font-mono">{filtered.length.toLocaleString()}</strong> 件
          </span>
        </div>

        {isLoading ? (
          <div className="glass-panel rounded-xl p-10 text-center text-sm opacity-75">読み込み中...</div>
        ) : errorMsg ? (
          <div className="glass-panel rounded-xl p-6 text-center text-sm text-rose-400 border border-rose-500/30">{errorMsg}</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
            {/* Left: Ranking List */}
            <div className="lg:col-span-5 space-y-2 max-h-[820px] overflow-y-auto pr-1">
              {filtered.length === 0 ? (
                <div className="glass-panel rounded-xl p-6 text-center text-xs opacity-70">
                  条件に一致する飲食店が見つかりません
                </div>
              ) : (
                filtered.slice(0, limit).map((v, idx) => {
                  const rank = idx + 1;
                  const isSel = selectedVenue?.venue_id === v.venue_id;
                  const shareUrl = getVenueShareUrl(v.venue_id);
                  const xUrl = buildXShareIntentUrl(
                    buildVenueShareText(v, rank, sortBy, payload?.fiscal_year_label),
                    shareUrl
                  );
                  return (
                    <div
                      key={v.venue_id}
                      onClick={() => handleSelectVenue(v.venue_id)}
                      className={`glass-panel rounded-xl p-3 border transition-colors cursor-pointer space-y-2 ${
                        isSel ? 'ring-2 ring-amber-500/70' : 'hover:border-amber-500/40'
                      }`}
                      style={{ borderColor: isSel ? 'rgb(245 158 11 / 0.7)' : 'var(--border-color)' }}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-start gap-2 min-w-0">
                          <span
                            className={`inline-flex items-center justify-center w-6 h-6 rounded-md text-xs font-bold shrink-0 ${
                              rank <= 3 ? 'bg-amber-500 text-white' : 'bg-slate-500/20'
                            }`}
                          >
                            {rank}
                          </span>
                          <div className="min-w-0">
                            <div className="font-bold text-sm leading-snug break-words">{v.venue_name}</div>
                            <div className="text-[11px] opacity-70 truncate flex items-center gap-1 mt-0.5">
                              <MapPin className="w-3 h-3 shrink-0" />
                              <span>{v.address || v.prefecture || '住所未記載'}</span>
                            </div>
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="font-mono font-bold text-sm">{formatYen(v.total_amount)}</div>
                          <div className="text-[10px] opacity-75">
                            <span className="font-semibold text-amber-400">{v.org_count}団体</span> / {v.tx_count}回
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1">
                          {v.top_parties.slice(0, 3).map((tp) => (
                            <span
                              key={tp.party}
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] bg-slate-500/15"
                            >
                              <span
                                className="w-1.5 h-1.5 rounded-full"
                                style={{ backgroundColor: partyColors[tp.party] || '#64748B' }}
                              />
                              {getPartyFormalName(tp.party)}
                            </span>
                          ))}
                        </div>
                        <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                          <a
                            href={buildGoogleMapsSearchUrl(v.venue_name, v.address, v.prefecture)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-2 py-1 rounded-md border text-[10px] hover:bg-sky-500/15 inline-flex items-center gap-1"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            Googleマップ
                            <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                          <a
                            href={xUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label="Xでシェア"
                            className="p-1 rounded-md border hover:bg-slate-500/20"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            <Share2 className="w-3 h-3" />
                          </a>
                          <button
                            type="button"
                            onClick={() => void handleCopyUrl(v.venue_id)}
                            aria-label="店舗URLをコピー"
                            className="p-1 rounded-md border hover:bg-slate-500/20 cursor-pointer"
                            style={{ borderColor: 'var(--border-color)' }}
                          >
                            {copiedId === v.venue_id ? (
                              <Check className="w-3 h-3 text-emerald-400" />
                            ) : (
                              <Copy className="w-3 h-3" />
                            )}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
              {filtered.length > limit && (
                <button
                  type="button"
                  onClick={() => setLimit((n) => n + 50)}
                  className="w-full py-2 rounded-xl border text-xs hover:bg-slate-500/10 cursor-pointer"
                  style={{ borderColor: 'var(--border-color)' }}
                >
                  さらに表示（残 {(filtered.length - limit).toLocaleString()} 件）
                </button>
              )}
            </div>

            {/* Right: Google Map + Selected Venue Detail */}
            <div className="lg:col-span-7 space-y-4">
              <div className="glass-panel rounded-xl overflow-hidden border" style={{ borderColor: 'var(--border-color)' }}>
                {apiKey ? (
                  <div className="h-[420px] lg:h-[480px] w-full">
                    <APIProvider apiKey={apiKey} language="ja" region="JP">
                      <GoogleMap
                        defaultCenter={DEFAULT_CENTER}
                        defaultZoom={12}
                        mapId="DEMO_MAP_ID"
                        internalUsageAttributionIds={['gmp_git_agentskills_v1']}
                        style={{ width: '100%', height: '100%' }}
                        gestureHandling="greedy"
                      >
                        <MapViewportFitter venues={mappableVenues} selected={selectedVenue} />
                        <ClusteredVenueMarkers venues={mappableVenues} onSelectVenue={handleSelectVenue} />
                        {selectedVenue && selectedVenue.lat != null && selectedVenue.lng != null && (
                          <AdvancedMarker
                            position={{ lat: selectedVenue.lat, lng: selectedVenue.lng }}
                            zIndex={1000}
                            onClick={() => handleSelectVenue(selectedVenue.venue_id)}
                          >
                            <Pin
                              background="#f59e0b"
                              borderColor="#78350f"
                              glyphColor="#ffffff"
                              scale={1.25}
                            />
                          </AdvancedMarker>
                        )}
                        {selectedVenue && selectedVenue.lat != null && selectedVenue.lng != null && (
                          <InfoWindow
                            position={{ lat: selectedVenue.lat, lng: selectedVenue.lng }}
                            onCloseClick={() => {
                              setSelectedId(null);
                              updateVenueQueryParam(null);
                            }}
                          >
                            <div className="text-slate-900 text-xs max-w-[240px] space-y-1">
                              <div className="font-bold text-sm">{selectedVenue.venue_name}</div>
                              <div className="text-slate-600">{selectedVenue.address}</div>
                              <div className="font-mono">
                                {selectedVenue.org_count}団体 / {selectedVenue.tx_count}回 / {formatYen(selectedVenue.total_amount)}
                              </div>
                            </div>
                          </InfoWindow>
                        )}
                      </GoogleMap>
                    </APIProvider>
                  </div>
                ) : (
                  <div className="p-6 space-y-3 bg-slate-900/40">
                    <div className="flex items-center gap-2 font-bold text-sm text-amber-400">
                      <MapPin className="w-4 h-4" />
                      Googleマップ埋め込み表示には API キー（Maps Demo Key 可）の設定が必要です
                    </div>
                    <p className="text-xs leading-relaxed opacity-85">
                      Google Maps Platform のデモキー（無料・課金登録不要）を取得し、
                      <code className="px-1.5 py-0.5 rounded bg-slate-800 mx-1">D:\dev\Giin\.env.local</code>
                      に <code className="px-1.5 py-0.5 rounded bg-slate-800 mx-1">VITE_GOOGLE_MAPS_API_KEY=...</code>
                      として保存して再ビルドすると、この領域にインタラクティブな Googleマップ（{mappableVenues.length}店のピン）が表示されます。
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <a
                        href="https://mapsplatform.google.com/maps-demo-key?utm_campaign=gmp_git_agentskills_v1"
                        target="_blank"
                        rel="noopener noreferrer"
                        className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium inline-flex items-center gap-1.5"
                      >
                        Maps Demo Key を取得
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                      {selectedVenue && (
                        <a
                          href={buildGoogleMapsSearchUrl(selectedVenue.venue_name, selectedVenue.address, selectedVenue.prefecture)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="px-3 py-1.5 rounded-lg border text-xs font-medium inline-flex items-center gap-1.5 hover:bg-slate-500/15"
                          style={{ borderColor: 'var(--border-color)' }}
                        >
                          選択中の店舗を Googleマップで開く
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Selected Venue Detail Card */}
              {selectedVenue ? (
                <div className="glass-panel rounded-xl p-4 border space-y-3" style={{ borderColor: 'var(--border-color)' }}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="text-[11px] font-semibold text-amber-400">
                        {sortBy === 'org_count' ? '利用団体数' : '利用金額'} ランキング #{selectedRank}
                      </div>
                      <h2 className="text-lg font-bold mt-0.5">{selectedVenue.venue_name}</h2>
                      <div className="text-xs opacity-75 flex items-center gap-1 mt-0.5">
                        <MapPin className="w-3.5 h-3.5 shrink-0" />
                        <span>{selectedVenue.address || selectedVenue.prefecture}</span>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <a
                        href={buildGoogleMapsSearchUrl(selectedVenue.venue_name, selectedVenue.address, selectedVenue.prefecture)}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="px-2.5 py-1.5 rounded-lg bg-sky-600/20 text-sky-300 border border-sky-500/30 text-xs font-medium inline-flex items-center gap-1 hover:bg-sky-600/30"
                      >
                        Googleマップ
                        <ExternalLink className="w-3 h-3" />
                      </a>
                      <a
                        href={buildXShareIntentUrl(
                          buildVenueShareText(selectedVenue, selectedRank, sortBy, payload?.fiscal_year_label),
                          getVenueShareUrl(selectedVenue.venue_id)
                        )}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="px-2.5 py-1.5 rounded-lg bg-slate-600/30 border text-xs font-medium inline-flex items-center gap-1 hover:bg-slate-600/50"
                        style={{ borderColor: 'var(--border-color)' }}
                      >
                        <Share2 className="w-3 h-3" />
                        Xでシェア
                      </a>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-lg p-2" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                      <div className="text-[10px] opacity-70">利用団体数</div>
                      <div className="font-mono font-bold text-sm text-amber-400">{selectedVenue.org_count}団体</div>
                    </div>
                    <div className="rounded-lg p-2" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                      <div className="text-[10px] opacity-70">利用総額</div>
                      <div className="font-mono font-bold text-sm">{formatYen(selectedVenue.total_amount)}</div>
                    </div>
                    <div className="rounded-lg p-2" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                      <div className="text-[10px] opacity-70">1回平均（{selectedVenue.tx_count}回）</div>
                      <div className="font-mono font-bold text-sm">{formatYen(selectedVenue.avg_amount)}</div>
                    </div>
                  </div>

                  <div>
                    <div className="text-xs font-bold mb-1.5">利用した主な政治団体</div>
                    <div className="space-y-1 max-h-56 overflow-y-auto pr-1">
                      {selectedVenue.top_orgs.map((o) => (
                        <div
                          key={o.org_id}
                          className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs"
                          style={{ backgroundColor: 'var(--bg-subtle)' }}
                        >
                          <div className="min-w-0 flex items-center gap-2">
                            <span
                              className="w-2 h-2 rounded-full shrink-0"
                              style={{ backgroundColor: partyColors[o.party] || '#64748B' }}
                            />
                            <button
                              type="button"
                              onClick={() => onOpenNodeInFlow(o.org_id)}
                              className="truncate hover:underline text-left cursor-pointer"
                            >
                              {o.org_name || o.org_id}
                            </button>
                            <span className="text-[10px] opacity-60 shrink-0">({getPartyFormalName(o.party)})</span>
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <span className="font-mono">{formatYen(o.amount)}</span>
                            <span className="text-[10px] opacity-60">({o.tx_count}回)</span>
                            {isSafeHttpUrl(o.pdf_url) && (
                              <a
                                href={o.pdf_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label="出典PDFを開く"
                                className="p-0.5 rounded text-sky-400 hover:bg-sky-500/15"
                              >
                                <ExternalLink className="w-3 h-3" />
                              </a>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                <div
                  className="glass-panel rounded-xl px-4 py-3 border text-xs"
                  style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
                >
                  左の一覧または地図上のピンをクリックすると、店舗の詳細と利用政治団体が表示されます（再クリックで選択解除）。
                </div>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
};
