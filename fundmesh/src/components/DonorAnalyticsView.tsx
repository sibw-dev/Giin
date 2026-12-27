import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Loader2,
  Moon,
  Network,
  Sun,
} from 'lucide-react';
import type {
  AppRoute,
  DonorAnalyticsPayload,
  MetaYear,
  ThemeMode,
} from '../types/graph';
import { fetchDonorAnalytics } from '../lib/api';
import {
  selectPreaggDonorAnalytics,
  selectPreaggPartyComparison,
  type DonorMetricMode,
  type DonorPartyCompareSort,
  type DonorScopeType,
  type DonorTypeFilter,
} from '../lib/donorAnalytics';
import { formatYen, getPartyFormalName } from '../lib/format';
import { RouteNav } from './RouteNav';
import { HEADER_BRAND_TITLE, useHeaderCollapsed } from '../lib/useHeaderCollapsed';

interface DonorAnalyticsViewProps {
  years: MetaYear[];
  fiscalYear: string;
  theme: ThemeMode;
  onChangeFiscalYear: (fy: string) => void;
  onToggleTheme: () => void;
  onNavigate: (route: AppRoute, search?: string) => void;
  onOpenNodeInFlow: (nodeId: string) => void;
}

function readInitialDonorParams(): {
  scopeType: DonorScopeType;
  scopeValue: string;
  donorType: DonorTypeFilter;
  metricMode: DonorMetricMode;
  colorMode: 'color' | 'mono';
  sortBy: DonorPartyCompareSort;
} {
  if (typeof window === 'undefined') {
    return {
      scopeType: 'all',
      scopeValue: 'all',
      donorType: 'all',
      metricMode: 'count',
      colorMode: 'color',
      sortBy: 'total_desc',
    };
  }
  const params = new URLSearchParams(window.location.search);
  const member = (params.get('member') || '').trim();
  const party = (params.get('party') || '').trim();
  const typeParam = (params.get('type') || '').trim();
  const metricParam = (params.get('metric') || '').trim();
  const colorParam = (params.get('color') || '').trim();
  const sortParam = (params.get('sort') || '').trim();

  const donorType: DonorTypeFilter =
    typeParam === '個人' || typeParam === '法人その他の団体' || typeParam === '政治団体'
      ? typeParam
      : 'all';
  const metricMode: DonorMetricMode = metricParam === 'amount' ? 'amount' : 'count';
  const colorMode: 'color' | 'mono' = colorParam === 'mono' ? 'mono' : 'color';
  const sortBy: DonorPartyCompareSort =
    sortParam === 'unique_desc' || sortParam === 'avg_desc' || sortParam === 'indiv_ratio_desc'
      ? sortParam
      : 'total_desc';

  if (member) {
    return { scopeType: 'member', scopeValue: member, donorType, metricMode, colorMode, sortBy };
  }
  if (party) {
    return { scopeType: 'party', scopeValue: party, donorType, metricMode, colorMode, sortBy };
  }
  return { scopeType: 'all', scopeValue: 'all', donorType, metricMode, colorMode, sortBy };
}

export const DonorAnalyticsView: React.FC<DonorAnalyticsViewProps> = ({
  years,
  fiscalYear,
  theme,
  onChangeFiscalYear,
  onToggleTheme,
  onNavigate,
  onOpenNodeInFlow,
}) => {
  const initial = useMemo(readInitialDonorParams, []);
  const [scopeType, setScopeType] = useState<DonorScopeType>(initial.scopeType);
  const [scopeValue, setScopeValue] = useState<string>(initial.scopeValue);
  const [donorType, setDonorType] = useState<DonorTypeFilter>(initial.donorType);
  const [metricMode, setMetricMode] = useState<DonorMetricMode>(initial.metricMode);
  const [colorMode, setColorMode] = useState<'color' | 'mono'>(initial.colorMode);
  const [sortBy, setSortBy] = useState<DonorPartyCompareSort>(initial.sortBy);
  const [headerCollapsed, setHeaderCollapsed] = useHeaderCollapsed();

  const [data, setData] = useState<DonorAnalyticsPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchDonorAnalytics(fiscalYear, controller.signal)
      .then((payload) => {
        if (controller.signal.aborted) return;
        setData(payload);
        setLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : '寄附者分析データの読み込みに失敗しました');
        setLoading(false);
      });
    return () => controller.abort();
  }, [fiscalYear]);

  // Sync URL query params on /donors
  useEffect(() => {
    if (typeof window === 'undefined' || window.location.pathname !== '/donors') return;
    const params = new URLSearchParams();
    if (fiscalYear && fiscalYear !== 'R7') params.set('year', fiscalYear);
    if (scopeType === 'member' && scopeValue) params.set('member', scopeValue);
    if (scopeType === 'party' && scopeValue) params.set('party', scopeValue);
    if (donorType !== 'all') params.set('type', donorType);
    if (metricMode !== 'count') params.set('metric', metricMode);
    if (colorMode !== 'color') params.set('color', colorMode);
    if (sortBy !== 'total_desc') params.set('sort', sortBy);
    const qs = params.toString();
    const nextUrl = `/donors${qs ? `?${qs}` : ''}`;
    const currentUrl = `${window.location.pathname}${window.location.search}`;
    if (nextUrl !== currentUrl) {
      window.history.replaceState(null, '', nextUrl);
    }
  }, [fiscalYear, scopeType, scopeValue, donorType, metricMode, colorMode, sortBy]);

  const partyColorMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const p of data?.parties || []) {
      if (p.name) map[p.name] = p.color || '#64748B';
    }
    return map;
  }, [data]);

  const partyMetaMap = useMemo(() => {
    const map: Record<string, { node_id: string; official_name: string; color: string }> = {};
    for (const p of data?.parties || []) {
      map[p.name] = { node_id: p.node_id, official_name: p.official_name || p.name, color: p.color || '#64748B' };
    }
    return map;
  }, [data]);

  const memberMetaMap = useMemo(() => {
    const map: Record<string, { id: string; node_id: string; name: string; party: string; house: string }> = {};
    for (const m of data?.members || []) {
      map[String(m.id)] = m;
    }
    return map;
  }, [data]);

  const memberDonorSet = useMemo(() => {
    if (data?.member_ids_with_donors) {
      return new Set(data.member_ids_with_donors.map(String));
    }
    const s = new Set<string>();
    for (const d of data?.donors || []) {
      for (const g of d.gifts || []) {
        if (g.mid) s.add(String(g.mid));
      }
    }
    return s;
  }, [data]);

  const partyCounts = useMemo(() => {
    if (data?.party_counts) return data.party_counts;
    const map: Record<string, number> = {};
    for (const d of data?.donors || []) {
      for (const g of d.gifts || []) {
        const mem = memberMetaMap[String(g.mid)];
        const p = mem?.party || g.party || '';
        if (p) map[p] = (map[p] || 0) + 1;
      }
    }
    return map;
  }, [data, memberMetaMap]);

  const partyOptions = useMemo(() => {
    const names = Array.from(new Set([...(data?.parties || []).map((p) => p.name), ...Object.keys(partyCounts)]));
    return names.sort((a, b) => (partyCounts[b] || 0) - (partyCounts[a] || 0) || a.localeCompare(b, 'ja'));
  }, [data, partyCounts]);

  const memberOptions = useMemo(() => {
    return [...(data?.members || [])].sort((a, b) => {
      const ha = memberDonorSet.has(String(a.id)) ? 0 : 1;
      const hb = memberDonorSet.has(String(b.id)) ? 0 : 1;
      if (ha !== hb) return ha - hb;
      return (parseInt(a.id, 10) || 0) - (parseInt(b.id, 10) || 0);
    });
  }, [data, memberDonorSet]);

  // Normalize scopeValue if scope options finish loading
  useEffect(() => {
    if (!data) return;
    if (scopeType === 'all') {
      if (scopeValue !== 'all') setScopeValue('all');
    } else if (scopeType === 'party') {
      if (!partyOptions.includes(scopeValue)) {
        setScopeValue(partyOptions[0] || '');
      }
    } else if (scopeType === 'member') {
      if (!memberMetaMap[scopeValue]) {
        const firstWithData = memberOptions[0]?.id || '';
        setScopeValue(firstWithData);
      }
    }
  }, [data, scopeType, scopeValue, partyOptions, memberMetaMap, memberOptions]);

  const stats = useMemo(() => {
    if (!data) return null;
    return selectPreaggDonorAnalytics(data, scopeType, scopeValue, donorType);
  }, [data, scopeType, scopeValue, donorType]);

  const partyComparison = useMemo(() => {
    if (!data) return [];
    return selectPreaggPartyComparison(data, donorType, sortBy, metricMode);
  }, [data, donorType, sortBy, metricMode]);

  const selectedFlowNodeId = useMemo(() => {
    if (scopeType === 'party') return partyMetaMap[scopeValue]?.node_id || '';
    if (scopeType === 'member') return memberMetaMap[scopeValue]?.node_id || '';
    return '';
  }, [scopeType, scopeValue, partyMetaMap, memberMetaMap]);

  const selectedFlowLabel = useMemo(() => {
    if (scopeType === 'party') return getPartyFormalName(scopeValue);
    if (scopeType === 'member') return memberMetaMap[scopeValue]?.name || scopeValue;
    return '';
  }, [scopeType, scopeValue, memberMetaMap]);

  const legendParties = stats ? (metricMode === 'amount' ? stats.partyOrderByAmount : stats.partyOrder) : [];
  const getPartyColor = (name: string) => partyColorMap[name] || '#64748B';

  const renderRatioBars = (
    items: NonNullable<typeof stats>['occupations'],
    maxRows: number | null,
    emptyMsg: string
  ) => {
    if (!stats || items.length === 0) {
      return <div className="py-6 text-center text-xs opacity-60">{emptyMsg}</div>;
    }
    const isAmount = metricMode === 'amount';
    const sorted = isAmount
      ? [...items].sort((a, b) => (b.amount - a.amount) || (b.count - a.count) || a.name.localeCompare(b.name, 'ja'))
      : items;
    const display = maxRows !== null ? sorted.slice(0, maxRows) : sorted;
    const valOf = (it: (typeof display)[number]) => (isAmount ? it.amount : it.count);
    const maxVal = Math.max(...display.map(valOf), 1);
    const top = display[0];
    const omitted = sorted.length > display.length ? ` / 全${sorted.length}区分中 上位${display.length}件表示` : '';

    return (
      <div className="grid grid-cols-[minmax(88px,130px)_1fr_auto] items-center gap-x-2.5 gap-y-2 text-xs">
        {display.map((item) => {
          const val = valOf(item);
          const pct = (isAmount ? item.amountRatio : item.ratio).toFixed(1);
          const formattedVal = isAmount ? formatYen(val) : `${val.toLocaleString('ja-JP')}者`;
          const breakdown = isAmount ? item.amountByParty : item.byParty;
          const activeParties = [...legendParties];
          for (const p of Object.keys(breakdown)) {
            if ((breakdown[p] || 0) > 0 && !activeParties.includes(p)) activeParties.push(p);
          }
          const segs = activeParties.filter((p) => (breakdown[p] || 0) > 0);
          const barTip = `${item.name}: ${formattedVal} (${segs
            .map((p) => `${p} ${isAmount ? formatYen(breakdown[p]) : `${breakdown[p]}者`}`)
            .join(', ')})`;

          return (
            <React.Fragment key={item.name}>
              <span className="truncate font-medium" title={item.name}>
                {item.name}
              </span>
              <div
                className="h-4 rounded overflow-hidden flex"
                style={{ backgroundColor: 'var(--bg-subtle)' }}
                title={barTip}
              >
                {colorMode === 'color' ? (
                  segs.map((p) => {
                    const pVal = breakdown[p] || 0;
                    const w = Math.max(0.4, (pVal / maxVal) * 100);
                    return (
                      <span
                        key={p}
                        style={{ width: `${w.toFixed(2)}%`, backgroundColor: getPartyColor(p) }}
                        title={`${p}: ${isAmount ? formatYen(pVal) : `${pVal}者`}`}
                      />
                    );
                  })
                ) : (
                  <span
                    className="h-full bg-blue-500"
                    style={{ width: `${Math.max(2, (val / maxVal) * 100).toFixed(1)}%` }}
                  />
                )}
              </div>
              <span className="font-mono text-[11px] whitespace-nowrap tabular-nums text-right">
                <span className="font-semibold">{formattedVal}</span>
                <span className="opacity-70 ml-1">({pct}%)</span>
              </span>
            </React.Fragment>
          );
        })}
        <div
          className="col-span-3 pt-1.5 mt-1 border-t text-[11px]"
          style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
        >
          最多: {top.name}（{isAmount ? formatYen(top.amount) : `${top.count.toLocaleString('ja-JP')}者`}・
          {(isAmount ? top.amountRatio : top.ratio).toFixed(1)}%）{omitted}
        </div>
      </div>
    );
  };

  return (
    <div className="w-screen h-screen overflow-y-auto" style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--text-primary)' }}>
      {/* Shared Top Bar */}
      <header
        className="sticky top-0 z-30 glass-panel border-b px-4 py-2.5 shadow-sm"
        style={{ borderColor: 'var(--border-color)' }}
      >
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          {headerCollapsed ? (
            <div className="w-full flex items-center justify-between gap-2">
              <a
                href="/"
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
                  e.preventDefault();
                  onNavigate('flow');
                }}
                className="flex items-center gap-2 min-w-0"
              >
                <div className="w-7 h-7 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow shrink-0">
                  <Network className="w-4 h-4" />
                </div>
                <span className="font-bold text-sm leading-tight tracking-tight truncate">
                  {HEADER_BRAND_TITLE}
                </span>
              </a>
              <button
                id="toggle-header-collapse"
                type="button"
                onClick={() => setHeaderCollapsed(false)}
                aria-label="メニューを開く"
                aria-expanded={false}
                title="メニューを開く"
                className="p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer shrink-0"
                style={{ borderColor: 'var(--border-color)' }}
              >
                <ChevronDown className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 w-full sm:w-auto min-w-0">
                <div className="flex items-center justify-between gap-2 w-full sm:w-auto">
                  <a
                    href="/"
                    onClick={(e) => {
                      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
                      e.preventDefault();
                      onNavigate('flow');
                    }}
                    className="flex items-center gap-2.5 shrink-0 min-w-0"
                  >
                    <div className="w-8 h-8 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow shrink-0">
                      <Network className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="font-bold text-sm leading-tight tracking-tight truncate">
                        {HEADER_BRAND_TITLE}
                      </div>
                      <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                        政治資金 寄附者分析
                      </div>
                    </div>
                  </a>
                  <button
                    type="button"
                    onClick={() => setHeaderCollapsed(true)}
                    aria-label="メニューをたたむ"
                    aria-expanded={true}
                    title="メニューをたたむ"
                    className="sm:hidden p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer shrink-0"
                    style={{ borderColor: 'var(--border-color)' }}
                  >
                    <ChevronUp className="w-4 h-4" />
                  </button>
                </div>
                <RouteNav activeRoute="donors" onNavigate={onNavigate} />
              </div>

              <div className="flex items-center gap-2 text-xs">
                {years.length > 0 && (
                  <select
                    value={fiscalYear}
                    onChange={(e) => onChangeFiscalYear(e.target.value)}
                    className="px-2 py-1.5 rounded-lg border text-xs cursor-pointer"
                    style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
                    aria-label="対象年度"
                  >
                    {years.map((y) => (
                      <option key={y.fiscal_year} value={y.fiscal_year}>
                        {y.label}
                      </option>
                    ))}
                  </select>
                )}
                <a
                  href="https://giin.sibw.dev/"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border hover:opacity-80 transition-opacity"
                  style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
                  title="国会議員ダッシュボード (Giin) を開く"
                >
                  <span>Giin</span>
                  <ExternalLink className="w-3 h-3" />
                </a>
                <button
                  type="button"
                  onClick={onToggleTheme}
                  title="テーマ切替"
                  aria-label="テーマ切替"
                  className="p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer"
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
                  className="hidden sm:inline-flex p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer"
                  style={{ borderColor: 'var(--border-color)' }}
                >
                  <ChevronUp className="w-4 h-4" />
                </button>
              </div>
            </>
          )}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6 flex flex-col gap-6">
        {/* Heading + Disclaimer */}
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold tracking-tight">政治資金 寄附者分析</h1>
              <p className="text-xs mt-1 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                ※ {data?.fiscal_year_label ? `${data.fiscal_year_label}分` : fiscalYear} 政治資金収支報告書（その7 寄附の内訳）より、政党・政党の支部・政治資金団体・国会議員関係政治団体への寄附を集計しています（「政治家ごと」選択時は政党本部を除いた議員関係団体のみ）。
                {data?.privacy_note || '個人情報保護のため、詳細住所・寄附者氏名は公開データに含めず、都道府県と職業区分のみで集計しています。'}
              </p>
            </div>
            {selectedFlowNodeId && (
              <button
                type="button"
                onClick={() => onOpenNodeInFlow(selectedFlowNodeId)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-500 transition-colors cursor-pointer shadow-sm shrink-0"
              >
                <Network className="w-3.5 h-3.5" />
                <span>{selectedFlowLabel} を資金フローで見る</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div
            role="status"
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg border text-[11px] leading-snug"
            style={{
              backgroundColor: 'var(--notice-bg)',
              borderColor: 'var(--notice-border)',
              color: 'var(--notice-text)',
            }}
          >
            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            <span>
              <strong className="font-semibold">注意:</strong>{' '}
              公開PDFからの自動抽出・名寄せによる集計のため、表示されている数値や関係性に誤り・欠落が含まれる場合があります。データの整合状況は{' '}
              <a
                href="/quality"
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
                  e.preventDefault();
                  onNavigate('quality');
                }}
                className="underline font-semibold"
              >
                データ品質ページ
              </a>{' '}
              で確認できます。
            </span>
          </div>
        </div>

        {/* Filters */}
        <section
          className="rounded-2xl border p-4 flex flex-wrap items-end gap-3 shadow-sm"
          style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
          aria-label="寄附者分析フィルタ"
        >
          <label className="flex flex-col gap-1 text-xs">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              集計単位
            </span>
            <select
              id="donor-scope-type"
              value={scopeType}
              onChange={(e) => {
                const next = e.target.value as DonorScopeType;
                setScopeType(next);
                if (next === 'all') setScopeValue('all');
                if (next === 'party') setScopeValue(partyOptions[0] || '');
                if (next === 'member') setScopeValue(memberOptions[0]?.id || '');
              }}
              className="px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              <option value="all">全体（政党・支部・政治資金団体・国会議員関係団体）</option>
              <option value="party">政党（会派）ごと</option>
              <option value="member">政治家ごと</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs min-w-[200px] max-w-[320px] flex-1">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              対象
            </span>
            <select
              id="donor-scope-value"
              value={scopeValue}
              disabled={scopeType === 'all'}
              onChange={(e) => setScopeValue(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer disabled:opacity-60"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              {scopeType === 'all' && <option value="all">全体（全政党・支部・政治資金団体・国会議員関係団体）</option>}
              {scopeType === 'party' &&
                partyOptions.map((p) => (
                  <option key={p} value={p}>
                    {getPartyFormalName(p)}
                    {partyCounts[p] ? ` (寄附${partyCounts[p].toLocaleString('ja-JP')}件)` : ''}
                  </option>
                ))}
              {scopeType === 'member' &&
                memberOptions.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.id} {m.name} ({m.party || '-'})
                    {memberDonorSet.has(String(m.id)) ? '' : ' [明細なし]'}
                  </option>
                ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              寄附者区分
            </span>
            <select
              id="donor-type-filter"
              value={donorType}
              onChange={(e) => setDonorType(e.target.value as DonorTypeFilter)}
              className="px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              <option value="all">すべて</option>
              <option value="個人">個人</option>
              <option value="法人その他の団体">法人その他の団体</option>
              <option value="政治団体">政治団体</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              集計基準
            </span>
            <select
              id="donor-metric-mode"
              value={metricMode}
              onChange={(e) => setMetricMode(e.target.value as DonorMetricMode)}
              className="px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              <option value="count">人数ベース（寄附者数）</option>
              <option value="amount">金額ベース（寄附総額）</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs">
            <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
              政党色分け
            </span>
            <select
              id="donor-party-color-mode"
              value={colorMode}
              onChange={(e) => setColorMode(e.target.value as 'color' | 'mono')}
              className="px-2.5 py-1.5 rounded-lg border text-xs cursor-pointer"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              <option value="color">あり（政党別色分け）</option>
              <option value="mono">なし（単色）</option>
            </select>
          </label>
        </section>

        {loading && (
          <div className="py-16 flex items-center justify-center gap-2.5 text-sm opacity-80">
            <Loader2 className="w-5 h-5 animate-spin" />
            <span>寄附者分析データを読み込み中...</span>
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-400">
            {error}
          </div>
        )}

        {!loading && !error && stats && (
          <>
            {/* KPI 4 Cards */}
            <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                { label: '寄附者数（ユニーク）', value: `${stats.uniqueCount.toLocaleString('ja-JP')}者` },
                { label: '寄附総額', value: stats.uniqueCount > 0 ? formatYen(stats.totalAmount) : '-' },
                { label: '平均寄附額（1者あたり）', value: stats.avgAmount !== null ? formatYen(stats.avgAmount) : '-' },
                { label: '対象団体数', value: `${(stats.orgCount ?? stats.memberCount).toLocaleString('ja-JP')}団体` },
              ].map((kpi) => (
                <div
                  key={kpi.label}
                  className="rounded-2xl border p-4 shadow-sm"
                  style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
                >
                  <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                    {kpi.label}
                  </div>
                  <div className="text-xl font-bold mt-1 tabular-nums">{kpi.value}</div>
                </div>
              ))}
            </section>

            {/* Party color legend */}
            {colorMode === 'color' && legendParties.length > 0 && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-1 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                {legendParties.map((p) => (
                  <span key={p} className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-full inline-block" style={{ backgroundColor: getPartyColor(p) }} />
                    <span>{p}</span>
                  </span>
                ))}
              </div>
            )}

            {/* Occupation & Prefecture Charts */}
            <section className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
              <div
                className="rounded-2xl border p-5 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <h2 className="text-sm font-bold mb-4">
                  {metricMode === 'amount' ? '職業の割合（金額ベース）' : '職業の割合（人数ベース）'}
                </h2>
                {renderRatioBars(stats.occupations, null, '該当条件の寄附データがありません。')}
              </div>

              <div
                className="rounded-2xl border p-5 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <h2 className="text-sm font-bold mb-4">
                  {metricMode === 'amount' ? '都道府県の割合（金額ベース）' : '都道府県の割合（人数ベース）'}
                </h2>
                {renderRatioBars(stats.prefectures, null, '該当条件の都道府県データがありません。')}
              </div>
            </section>

            {/* Party Comparison Grid */}
            <section className="flex flex-col gap-3 pb-8">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-bold">政党（会派）別 横並び傾向比較</h2>
                  <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                    表示対象: {partyComparison.length} 政党・会派（区分: {donorType === 'all' ? '全区分' : donorType} / 政党名クリックで上段の詳細グラフを切替）
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <label className="inline-flex items-center gap-1.5 text-xs">
                    <span style={{ color: 'var(--text-secondary)' }}>並び順:</span>
                    <select
                      value={sortBy}
                      onChange={(e) => setSortBy(e.target.value as DonorPartyCompareSort)}
                      className="px-2 py-1 rounded-lg border text-xs cursor-pointer"
                      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
                    >
                      <option value="total_desc">寄附総額 順</option>
                      <option value="unique_desc">寄附者数 順</option>
                      <option value="avg_desc">平均寄附額 順</option>
                      <option value="indiv_ratio_desc">個人寄附比率 順</option>
                    </select>
                  </label>

                  <div className="flex items-center gap-2.5 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    <span className="inline-flex items-center gap-1">
                      <span className="w-2.5 h-2.5 rounded-sm bg-sky-500 inline-block" />
                      個人
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <span className="w-2.5 h-2.5 rounded-sm bg-amber-500 inline-block" />
                      法人その他の団体
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <span className="w-2.5 h-2.5 rounded-sm bg-violet-500 inline-block" />
                      政治団体
                    </span>
                  </div>
                </div>
              </div>

              {partyComparison.length === 0 ? (
                <div
                  className="rounded-2xl border p-8 text-center text-xs opacity-60"
                  style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
                >
                  比較対象の政党データがありません。
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                  {partyComparison.map((item) => {
                    const isSelected = scopeType === 'party' && scopeValue === item.party;
                    const pColor = getPartyColor(item.party);
                    const pNodeId = partyMetaMap[item.party]?.node_id || '';
                    const metricSuffix = metricMode === 'amount' ? '（金額比）' : '（人数比）';
                    const rInd = item.typeRatios['個人'];
                    const rCorp = item.typeRatios['法人その他の団体'];
                    const rOrg = item.typeRatios['政治団体'];
                    const maxOcc = Math.max(...item.topOccupations.map((o) => o.value), 1);

                    return (
                      <div
                        key={item.party}
                        className={`rounded-2xl border p-4 shadow-sm flex flex-col gap-3 transition-shadow ${
                          isSelected ? 'ring-2 ring-blue-500' : ''
                        }`}
                        style={{
                          backgroundColor: 'var(--bg-card)',
                          borderColor: isSelected ? 'var(--accent)' : 'var(--border-color)',
                          borderTopWidth: colorMode === 'color' ? '3px' : undefined,
                          borderTopColor: colorMode === 'color' ? pColor : undefined,
                        }}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              setScopeType('party');
                              setScopeValue(item.party);
                              window.scrollTo({ top: 0, behavior: 'smooth' });
                            }}
                            className="inline-flex items-center gap-2 font-bold text-sm hover:underline cursor-pointer min-w-0 text-left"
                          >
                            {colorMode === 'color' && (
                              <span
                                className="w-2.5 h-2.5 rounded-full shrink-0"
                                style={{ backgroundColor: pColor }}
                              />
                            )}
                            <span className="truncate">{getPartyFormalName(item.party)}</span>
                          </button>

                          <div className="flex items-center gap-1.5 shrink-0">
                            <span
                              className="px-2 py-0.5 rounded-full text-[10px] font-medium"
                              style={{ backgroundColor: 'var(--bg-subtle)', color: 'var(--text-secondary)' }}
                              title={item.memberCount > 0 ? `紐づく国会議員: ${item.memberCount}名` : undefined}
                            >
                              {(item.orgCount ?? item.memberCount).toLocaleString('ja-JP')}団体
                            </span>
                            {pNodeId && (
                              <button
                                type="button"
                                onClick={() => onOpenNodeInFlow(pNodeId)}
                                title={`${getPartyFormalName(item.party)} を資金フローで表示`}
                                className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full text-[10px] font-medium border hover:bg-blue-500/15 text-blue-400 cursor-pointer"
                                style={{ borderColor: 'var(--border-color)' }}
                              >
                                <Network className="w-2.5 h-2.5" />
                                <span>フロー</span>
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="grid grid-cols-3 gap-2 text-center py-2 rounded-xl" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                          <div>
                            <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>寄附者数</div>
                            <div className="text-xs font-bold tabular-nums">{item.uniqueCount.toLocaleString('ja-JP')}者</div>
                          </div>
                          <div>
                            <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>寄附総額</div>
                            <div className="text-xs font-bold tabular-nums">{formatYen(item.totalAmount)}</div>
                          </div>
                          <div>
                            <div className="text-[10px]" style={{ color: 'var(--text-secondary)' }}>平均額</div>
                            <div className="text-xs font-bold tabular-nums">{formatYen(item.avgAmount)}</div>
                          </div>
                        </div>

                        <div>
                          <div className="text-[10px] font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                            寄附者区分構成{metricSuffix}
                          </div>
                          <div className="h-2.5 rounded-full overflow-hidden flex" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                            <div className="bg-sky-500" style={{ width: `${rInd}%` }} title={`個人 ${rInd.toFixed(1)}%`} />
                            <div className="bg-amber-500" style={{ width: `${rCorp}%` }} title={`法人その他の団体 ${rCorp.toFixed(1)}%`} />
                            <div className="bg-violet-500" style={{ width: `${rOrg}%` }} title={`政治団体 ${rOrg.toFixed(1)}%`} />
                          </div>
                          <div className="flex justify-between text-[10px] mt-1 tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                            <span>個人 {rInd.toFixed(1)}%</span>
                            <span>法人 {rCorp.toFixed(1)}%</span>
                            <span>政治団体 {rOrg.toFixed(1)}%</span>
                          </div>
                        </div>

                        <div>
                          <div className="text-[10px] font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                            主な職業 上位3{metricSuffix}
                          </div>
                          <div className="flex flex-col gap-1">
                            {item.topOccupations.map((o) => (
                              <div key={o.name} className="grid grid-cols-[minmax(60px,100px)_1fr_38px] items-center gap-2 text-[11px]">
                                <span className="truncate" title={o.name}>{o.name}</span>
                                <div className="h-2 rounded overflow-hidden" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                                  <div
                                    className="h-full bg-blue-500/80"
                                    style={{ width: `${Math.max(4, (o.value / maxOcc) * 100).toFixed(1)}%` }}
                                  />
                                </div>
                                <span className="text-right font-mono text-[10px] tabular-nums">{o.ratio.toFixed(1)}%</span>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div>
                          <div className="text-[10px] font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                            主な都道府県 上位3{metricSuffix}
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {item.topPrefectures.map((p) => (
                              <span
                                key={p.name}
                                className="px-2 py-0.5 rounded-full text-[10px] tabular-nums"
                                style={{ backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)' }}
                              >
                                {p.name} {p.ratio.toFixed(1)}%
                              </span>
                            ))}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
};
