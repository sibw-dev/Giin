import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Search, Sun, Moon, Network, ExternalLink, X, AlertTriangle, Loader2, SlidersHorizontal, ChevronDown, ChevronUp, RotateCcw } from 'lucide-react';
import type { AppRoute, FilterState, GraphNodeRow, MetaYear, ThemeMode } from '../types/graph';
import { isSearchIndexReady, preloadSearchIndex, searchNodes } from '../lib/api';
import { formatNodeSubline, formatYenCompact, getNodeTypeLabel, getPartyFormalName, isPartyHqNode } from '../lib/format';
import { RouteNav } from './RouteNav';
import { HEADER_BRAND_TAGLINE, HEADER_BRAND_TITLE, useHeaderCollapsed } from '../lib/useHeaderCollapsed';

interface HeaderBarProps {
  years: MetaYear[];
  filters: FilterState;
  theme: ThemeMode;
  onChangeFilters: (patch: Partial<FilterState>) => void;
  onResetFilters?: () => void;
  onToggleTheme: () => void;
  onSelectSearchResult: (node: GraphNodeRow) => void;
  onHeightChange?: (bottomPx: number) => void;
  activeRoute: AppRoute;
  onNavigate: (route: AppRoute, search?: string) => void;
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  years,
  filters,
  theme,
  onChangeFilters,
  onResetFilters,
  onToggleTheme,
  onSelectSearchResult,
  onHeightChange,
  activeRoute,
  onNavigate,
}) => {
  const [query, setQuery] = useState('');
  const [isComposing, setIsComposing] = useState(false);
  const [results, setResults] = useState<GraphNodeRow[]>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [isSearching, setIsSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);
  const [open, setOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(true);
  const [collapsed, setCollapsed] = useHeaderCollapsed();
  const headerRef = useRef<HTMLElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const debounceTimerRef = useRef<number | null>(null);
  const searchAbortRef = useRef<AbortController | null>(null);

  const activeFilterCount =
    (filters.minAmount > 0 ? 1 : 0) +
    (!filters.showIndividuals ? 1 : 0) +
    (!filters.showEdges ? 1 : 0);

  useEffect(() => {
    const el = headerRef.current;
    if (!el || !onHeightChange) return;
    const report = () => {
      onHeightChange(Math.ceil(el.getBoundingClientRect().bottom));
    };
    report();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', report);
      return () => window.removeEventListener('resize', report);
    }
    const ro = new ResizeObserver(report);
    ro.observe(el);
    window.addEventListener('resize', report);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', report);
    };
  }, [onHeightChange, collapsed]);

  const runSearchNow = useCallback(
    async (rawQuery: string) => {
      const trimmed = rawQuery.trim();
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
      if (searchAbortRef.current) {
        searchAbortRef.current.abort();
      }
      if (!trimmed) {
        setIsSearching(false);
        setHasSearched(false);
        setResults([]);
        setOpen(false);
        return;
      }

      const controller = new AbortController();
      searchAbortRef.current = controller;
      setIsSearching(true);
      setOpen(true);

      try {
        const hits = await searchNodes(filters.fiscalYear, trimmed, 15, controller.signal);
        if (controller.signal.aborted) return;
        setResults(hits);
        setActiveIndex(-1);
        setHasSearched(true);
        setIsSearching(false);
        setOpen(true);
      } catch (err) {
        if ((err as { name?: string })?.name === 'AbortError' || controller.signal.aborted) return;
        setResults([]);
        setHasSearched(true);
        setIsSearching(false);
      }
    },
    [filters.fiscalYear]
  );

  useEffect(() => {
    if (isComposing) return;
    const trimmed = query.trim();
    if (!trimmed) {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
      if (searchAbortRef.current) {
        searchAbortRef.current.abort();
        searchAbortRef.current = null;
      }
      setIsSearching(false);
      setHasSearched(false);
      setResults([]);
      setOpen(false);
      return;
    }

    const delayMs = isSearchIndexReady(filters.fiscalYear) ? 120 : 400;
    debounceTimerRef.current = window.setTimeout(() => {
      debounceTimerRef.current = null;
      void runSearchNow(query);
    }, delayMs);

    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
      if (searchAbortRef.current) {
        searchAbortRef.current.abort();
        searchAbortRef.current = null;
      }
    };
  }, [query, isComposing, filters.fiscalYear, runSearchNow]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  return (
    <header
      ref={headerRef}
      className="fixed top-3 left-3 right-3 z-30 glass-panel rounded-2xl px-4 py-2 shadow-xl flex flex-col gap-2"
    >
      {collapsed ? (
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-7 h-7 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow shrink-0">
              <Network className="w-4 h-4" />
            </div>
            <span className="font-bold text-sm leading-tight tracking-tight truncate">
              {HEADER_BRAND_TITLE}
            </span>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => onNavigate('quality')}
              title="データ品質ページへ（データ整合状況）"
              aria-label="データ品質ページへ（データ整合状況）"
              className="p-1.5 rounded-lg border hover:opacity-80 transition-opacity cursor-pointer"
              style={{
                backgroundColor: 'var(--notice-bg)',
                borderColor: 'var(--notice-border)',
                color: 'var(--notice-text)',
              }}
            >
              <AlertTriangle className="w-3.5 h-3.5" />
            </button>
            <button
              id="toggle-header-collapse"
              type="button"
              onClick={() => setCollapsed(false)}
              aria-label="メニューを開く"
              aria-expanded={false}
              title="メニューを開く"
              className="p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer"
              style={{ borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            >
              <ChevronDown className="w-4 h-4" />
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* Top 1-row bar: Title | Search | Compact Actions */}
          <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 justify-between">
            {/* Product Title & Route Nav */}
            <div className="flex flex-wrap items-center gap-2.5 sm:gap-3 w-full sm:w-auto min-w-0">
              <div className="flex items-center justify-between gap-2 w-full sm:w-auto">
                <div className="flex items-center gap-2.5 shrink-0 min-w-0">
                  <div className="w-8 h-8 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow shrink-0">
                    <Network className="w-4 h-4" />
                  </div>
                  <div className="min-w-0">
                    <div className="font-bold text-sm leading-tight tracking-tight truncate">
                      {HEADER_BRAND_TITLE}
                    </div>
                    <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                      {HEADER_BRAND_TAGLINE}
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setCollapsed(true)}
                  aria-label="メニューをたたむ"
                  aria-expanded={true}
                  title="メニューをたたむ"
                  className="sm:hidden p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer shrink-0"
                  style={{ borderColor: 'var(--border-color)' }}
                >
                  <ChevronUp className="w-4 h-4" />
                </button>
              </div>
              <RouteNav activeRoute={activeRoute} onNavigate={onNavigate} />
            </div>

            {/* Search Box */}
            <div ref={boxRef} className="relative flex-1 w-full sm:w-auto min-w-[200px] sm:max-w-[380px]">
        <div className="relative flex items-center">
          <Search className="w-4 h-4 absolute left-2.5 opacity-60 pointer-events-none" />
          <input
            id="fundmesh-search"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onCompositionStart={() => setIsComposing(true)}
            onCompositionEnd={(e) => {
              setIsComposing(false);
              setQuery(e.currentTarget.value);
            }}
            onFocus={() => {
              void preloadSearchIndex(filters.fiscalYear);
              if (results.length > 0 || isSearching || (hasSearched && query.trim())) {
                setOpen(true);
              }
            }}
            onKeyDown={(e) => {
              if (isComposing) return;
              if (e.key === 'ArrowDown') {
                if (open && results.length > 0) {
                  e.preventDefault();
                  setActiveIndex((idx) => (idx + 1) % results.length);
                }
              } else if (e.key === 'ArrowUp') {
                if (open && results.length > 0) {
                  e.preventDefault();
                  setActiveIndex((idx) => (idx <= 0 ? results.length - 1 : idx - 1));
                }
              } else if (e.key === 'Escape') {
                setOpen(false);
                setActiveIndex(-1);
                e.currentTarget.blur();
              } else if (e.key === 'Enter' && query.trim()) {
                e.preventDefault();
                if (open && activeIndex >= 0 && activeIndex < results.length) {
                  onSelectSearchResult(results[activeIndex]);
                  setOpen(false);
                  setActiveIndex(-1);
                } else {
                  void runSearchNow(query);
                }
              }
            }}
            placeholder="政党・議員・政治団体・法人を検索..."
            className="w-full pl-8 pr-7 py-1.5 text-xs rounded-lg border outline-none focus:ring-2 focus:ring-blue-500/40"
            style={{
              backgroundColor: 'var(--bg-subtle)',
              borderColor: 'var(--border-color)',
              color: 'var(--text-primary)',
            }}
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setResults([]);
                setIsSearching(false);
                setHasSearched(false);
                setOpen(false);
              }}
              className="absolute right-2 opacity-60 hover:opacity-100 cursor-pointer"
              aria-label="検索クリア"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {open && (isSearching || results.length > 0 || (hasSearched && query.trim())) && (
          <div
            className="absolute left-0 right-0 mt-1.5 rounded-xl border shadow-2xl max-h-72 overflow-y-auto z-50"
            style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
          >
            {isSearching && (
              <div className="px-3 py-2.5 text-xs flex items-center gap-2 opacity-80">
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                <span>検索中...</span>
              </div>
            )}
            {!isSearching && results.length === 0 && hasSearched && query.trim() && (
              <div className="px-3 py-2.5 text-xs opacity-70">一致する結果がありません</div>
            )}
            {results.map((node, idx) => (
              <button
                key={node.node_id}
                type="button"
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => {
                  onSelectSearchResult(node);
                  setOpen(false);
                  setActiveIndex(-1);
                }}
                className={`w-full text-left px-3 py-2 text-xs hover:bg-blue-500/10 flex items-center justify-between gap-2 border-b last:border-b-0 cursor-pointer ${
                  idx === activeIndex ? 'bg-blue-500/15' : ''
                }`}
                style={{ borderColor: 'var(--border-color)' }}
              >
                <div className="min-w-0">
                  <div className="font-semibold truncate flex items-center gap-1.5">
                    <span
                      className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: node.color }}
                    />
                    <span className="truncate">{node.label}</span>
                  </div>
                  <div className="text-[10px] opacity-70">
                    {[
                      getNodeTypeLabel(node.node_type, node.org_category),
                      node.party_name && !isPartyHqNode(node) ? getPartyFormalName(node.party_name) : '',
                      formatNodeSubline(node),
                    ]
                      .filter(Boolean)
                      .join(' / ')}
                  </div>
                </div>
                <span className="text-[11px] font-mono shrink-0 opacity-80">
                  {formatYenCompact(node.total_volume)}
                </span>
              </button>
            ))}
          </div>
        )}
      </div>

        {/* Compact Actions */}
        <div className="flex items-center gap-2 text-xs shrink-0">
          <button
            id="toggle-filters"
            type="button"
            onClick={() => setFiltersOpen((v) => !v)}
            aria-expanded={filtersOpen}
            aria-controls="header-filters-row"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border hover:bg-slate-500/15 transition-colors cursor-pointer"
            style={{
              backgroundColor: filtersOpen ? 'var(--bg-subtle)' : undefined,
              borderColor: activeFilterCount > 0 ? 'var(--accent)' : 'var(--border-color)',
              color: 'var(--text-primary)',
            }}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            <span>フィルタ</span>
            {activeFilterCount > 0 && (
              <span className="px-1.5 py-0.2 rounded-full text-[10px] font-semibold bg-blue-600 text-white leading-tight">
                {activeFilterCount}
              </span>
            )}
            {filtersOpen ? <ChevronUp className="w-3.5 h-3.5 opacity-70" /> : <ChevronDown className="w-3.5 h-3.5 opacity-70" />}
          </button>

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
            id="theme-toggle"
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
            onClick={() => setCollapsed(true)}
            aria-label="メニューをたたむ"
            aria-expanded={true}
            title="メニューをたたむ"
            className="hidden sm:inline-flex p-1.5 rounded-lg border hover:bg-slate-500/20 transition-colors cursor-pointer"
            style={{ borderColor: 'var(--border-color)' }}
          >
            <ChevronUp className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Collapsible Filter Controls */}
      {filtersOpen && (
        <div
          id="header-filters-row"
          className="flex flex-wrap items-center gap-2 text-xs pt-2 border-t"
          style={{ borderColor: 'var(--border-color)' }}
        >
          <select
            id="filter-year"
            value={filters.fiscalYear}
            onChange={(e) => onChangeFilters({ fiscalYear: e.target.value })}
            className="px-2 py-1.5 rounded-lg border text-xs cursor-pointer"
            style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            aria-label="対象年度"
          >
            {years.map((y) => (
              <option key={y.fiscal_year} value={y.fiscal_year}>
                {y.label} ({y.org_count}団体)
              </option>
            ))}
          </select>

          <select
            id="filter-min-amount"
            value={String(filters.minAmount)}
            onChange={(e) => onChangeFilters({ minAmount: Number(e.target.value) })}
            className="px-2 py-1.5 rounded-lg border text-xs cursor-pointer"
            style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
            aria-label="金額下限"
          >
            <option value="0">金額下限なし</option>
            <option value="100000">10万円以上</option>
            <option value="500000">50万円以上</option>
            <option value="1000000">100万円以上</option>
            <option value="5000000">500万円以上</option>
          </select>

          <label className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border cursor-pointer select-none" style={{ borderColor: 'var(--border-color)' }}>
            <input
              type="checkbox"
              checked={filters.showIndividuals}
              onChange={(e) => onChangeFilters({ showIndividuals: e.target.checked })}
            />
            <span>個人</span>
          </label>

          <label
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border cursor-pointer select-none"
            style={{ borderColor: 'var(--border-color)' }}
            title="エッジ（資金フロー線）の表示／非表示を切り替えます"
          >
            <input
              id="filter-show-edges"
              type="checkbox"
              checked={filters.showEdges}
              onChange={(e) => onChangeFilters({ showEdges: e.target.checked })}
            />
            <span>エッジ</span>
          </label>

          {activeFilterCount > 0 && onResetFilters && (
            <button
              id="reset-filters"
              type="button"
              onClick={onResetFilters}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-blue-500/50 text-blue-400 hover:bg-blue-500/15 cursor-pointer"
              title="フィルタ条件を初期状態に戻します"
            >
              <RotateCcw className="w-3 h-3" />
              <span>リセット ({activeFilterCount})</span>
            </button>
          )}
        </div>
      )}

      {/* WIP Data Disclaimer Banner */}
      <div
        role="status"
        className="w-full flex items-center gap-2 px-3 py-1.5 rounded-lg border text-[11px] leading-snug"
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
        </>
      )}
    </header>
  );
};
