import React, { useEffect, useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Info,
  Loader2,
  Moon,
  Network,
  Sun,
} from 'lucide-react';
import type {
  AppRoute,
  DataQualityPayload,
  MetaYear,
  QualityOrgCoverageRow,
  QualityPriorityMatrixRow,
  ThemeMode,
} from '../types/graph';
import { fetchDataQuality } from '../lib/api';
import { RouteNav } from './RouteNav';
import { HEADER_BRAND_TITLE, useHeaderCollapsed } from '../lib/useHeaderCollapsed';
import { PriorityMatrixTrendChart } from './PriorityMatrixTrendChart';
import { MeceStackedAreaChart } from './MeceStackedAreaChart';

interface DataQualityViewProps {
  years: MetaYear[];
  fiscalYear: string;
  theme: ThemeMode;
  onChangeFiscalYear: (fy: string) => void;
  onToggleTheme: () => void;
  onNavigate: (route: AppRoute, search?: string) => void;
}

type PrefSortMode = 'code_asc' | 'rate_desc' | 'rate_asc' | 'total_desc';

function formatGeneratedAt(iso: string): string {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'Asia/Tokyo',
  }) + ' JST';
}

function pctOf(part: number, total: number): string {
  return total > 0 ? ((part / total) * 100).toFixed(1) : '0.0';
}

const CoverageBar: React.FC<{ row: QualityOrgCoverageRow; heightClass?: string }> = ({
  row,
  heightClass = 'h-2.5',
}) => {
  const mPct = pctOf(row.matched_orgs, row.total_orgs);
  const seOrgs = row.source_error_orgs ?? 0;
  const sePct = pctOf(seOrgs, row.total_orgs);
  const aPct = pctOf(row.adjusting_orgs, row.total_orgs);
  const zPct = pctOf(row.zero_excluded_orgs, row.total_orgs);
  const tip = `総括表一致 ${row.matched_orgs.toLocaleString('ja-JP')} (${mPct}%) / 原本記載ミス ${seOrgs.toLocaleString('ja-JP')} (${sePct}%) / 総括表不一致 ${row.adjusting_orgs.toLocaleString('ja-JP')} (${aPct}%) / 対象外(0円) ${row.zero_excluded_orgs.toLocaleString('ja-JP')} (${zPct}%) / 未データ化 ${row.undigitized_orgs.toLocaleString('ja-JP')} (${pctOf(row.undigitized_orgs, row.total_orgs)}%)`;

  return (
    <div
      className={`flex-1 ${heightClass} rounded-full overflow-hidden flex`}
      style={{ backgroundColor: 'var(--bg-subtle)' }}
      title={tip}
    >
      <div className="bg-emerald-500/85" style={{ width: `${mPct}%` }} />
      {seOrgs > 0 && <div className="bg-violet-500/85" style={{ width: `${sePct}%` }} />}
      <div className="bg-amber-500/90" style={{ width: `${aPct}%` }} />
      <div className="bg-slate-400/75" style={{ width: `${zPct}%` }} />
    </div>
  );
};

const CoverageTable: React.FC<{
  title: string;
  subtitle?: string;
  rows: QualityOrgCoverageRow[];
  totalRow?: QualityOrgCoverageRow;
  headerRight?: React.ReactNode;
}> = ({ title, subtitle, rows, totalRow, headerRight }) => {
  const renderRow = (row: QualityOrgCoverageRow, isTotal = false) => (
    <tr
      key={row.key}
      className={`border-t text-xs ${isTotal ? 'font-bold' : ''}`}
      style={{ borderColor: 'var(--border-color)' }}
    >
      <td className="py-2.5 pr-3 whitespace-nowrap">{row.label}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums">{row.total_orgs.toLocaleString('ja-JP')}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-emerald-400">{row.matched_orgs.toLocaleString('ja-JP')}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-violet-400">{(row.source_error_orgs ?? 0).toLocaleString('ja-JP')}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-amber-400">{row.adjusting_orgs.toLocaleString('ja-JP')}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums text-slate-400">{row.zero_excluded_orgs.toLocaleString('ja-JP')}</td>
      <td className="py-2.5 px-2 text-right font-mono tabular-nums opacity-70">{row.undigitized_orgs.toLocaleString('ja-JP')}</td>
      <td className="py-2.5 pl-3 w-48">
        <div className="flex items-center gap-2">
          <CoverageBar row={row} heightClass="h-2" />
          <span className="w-12 text-right font-mono text-[11px] tabular-nums">
            {row.processed_rate.toFixed(1)}%
          </span>
        </div>
      </td>
    </tr>
  );

  return (
    <section
      className="rounded-2xl border p-5 shadow-sm overflow-x-auto"
      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div>
          <h2 className="text-sm font-bold">{title}</h2>
          {subtitle && (
            <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
              {subtitle}
            </p>
          )}
        </div>
        {headerRight}
      </div>
      <table className="w-full min-w-[680px] border-collapse">
        <thead>
          <tr className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            <th className="py-1.5 pr-3 text-left font-medium">区分</th>
            <th className="py-1.5 px-2 text-right font-medium">総団体数</th>
            <th className="py-1.5 px-2 text-right font-medium">総括表一致</th>
            <th className="py-1.5 px-2 text-right font-medium">原本記載ミス</th>
            <th className="py-1.5 px-2 text-right font-medium">総括表不一致</th>
            <th className="py-1.5 px-2 text-right font-medium">対象外(0円)</th>
            <th className="py-1.5 px-2 text-right font-medium">未データ化</th>
            <th className="py-1.5 pl-3 text-right font-medium">処理済率</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => renderRow(r, false))}
          {totalRow && renderRow(totalRow, true)}
        </tbody>
      </table>
    </section>
  );
};

const PriorityMatrixTable: React.FC<{
  rows: QualityPriorityMatrixRow[];
}> = ({ rows }) => {
  const fmt = (n: number) => n.toLocaleString('ja-JP');
  return (
    <section
      className="rounded-2xl border p-5 shadow-sm overflow-x-auto"
      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
    >
      <div className="mb-3">
        <h2 className="text-sm font-bold">属性別・優先順位別 データ整備状況 Matrix</h2>
        <div
          className="text-[11px] mt-1 leading-relaxed space-y-0.5"
          style={{ color: 'var(--text-secondary)' }}
        >
          <p>
            優先順位 1〜8 は重複を許容する非 MECE 区分。<strong>団体収支</strong>: データ化済 ＝ 総括表一致 ＋ 原本ミス（公開原本自体の記載不整合・総括表不一致から分離） ＋ 総括表不一致。カバー率 ＝（データ化済 ＋ 0円除外）÷ 総団体数、総括表不一致率 ＝ 総括表不一致 ÷ データ化済。
          </p>
          <p>
            <strong>団体間突合ペア（5区分 MECE）</strong>: 一致 ＋ 法定基準差［5万円以下］ ＋ 科目差［党費・年会費等の明細非記載科目］ ＋ 名義差［関係議員個人・関係別団体名義での同額一致計上］ ＋ 要解消 ＝ 全ペア数。
          </p>
          <p>
            <strong>非一致内訳（4区分 MECE）</strong>: 金額不一致 ＋ 片側漏れ ＋ 未データ化［相手先がカタログ未データ化に一致］ ＋ 相手先欠落［未収載・名寄せ外・解散等］ ＝ 要解消（報告書単位の原本ミスは含めません）。
          </p>
          <p>
            <strong>優先順位 5 の定義</strong>: 優先順位 1〜4 のいずれかと資金授受がある政治団体（1〜4 自身除く）について、<strong>公開カタログ（R7 定期公表＋取得済解散分）に実在する団体を母数</strong>（0円除外を含む）とし、カタログ外未収載（非公開解散・R8 初回・表記ゆれ等）は「整備フェーズ」欄に <strong>要対応</strong>（5万円超等の要解消ペアあり：非一致内訳の「相手先欠落」へ計上）と <strong>5万円以下等</strong>（法定基準差・科目差・名義差により現行突合ルール上で要解消ペア 0 件：任意記載や 5 万円ちょうどの支出等で相手先報告書に記載される場合あり）に分離して併記しています。また、優先順位 5 行の団体間突合ペア列は <strong>1〜4 ↔ 5 の直接ペア限定</strong>（5↔5 および 2-hop の 5↔7/8 は対象外・推移グラフ上で定義変更前の 20,039 件から段差あり）です。
          </p>
        </div>
      </div>
      <table className="w-full min-w-[1180px] border-collapse">
        <thead>
          <tr className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            <th className="py-1.5 pr-2 text-center font-medium whitespace-nowrap">優先順位</th>
            <th className="py-1.5 px-2 text-left font-medium whitespace-nowrap">属性（非 MECE）</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">総団体数</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">0円除外</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">未データ化</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">カバー率</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">データ化済 (総括表一致 / 原本ミス / 総括表不一致)</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">総括表不一致率</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">団体間突合ペア (一致 / 法定基準差 / 科目差 / 名義差 / 要解消)</th>
            <th className="py-1.5 px-2 text-right font-medium whitespace-nowrap">非一致内訳 (金額不一致 / 片側漏れ / 未データ化 / 相手先欠落)</th>
            <th className="py-1.5 pl-2 text-left font-medium whitespace-nowrap">整備フェーズ</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.priority_rank}
              className="border-t text-xs"
              style={{ borderColor: 'var(--border-color)' }}
            >
              <td className="py-2.5 pr-2 text-center font-bold font-mono tabular-nums">{row.priority_rank}</td>
              <td className="py-2.5 px-2 font-medium">{row.label}</td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums whitespace-nowrap">
                {fmt(row.total_orgs)}
                {row.is_known_only && (
                  <span className="ml-1 text-[10px] font-sans" style={{ color: 'var(--text-secondary)' }}>
                    (既知)
                  </span>
                )}
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums text-slate-400 whitespace-nowrap">
                {row.zero_excluded_orgs === null ? '—' : fmt(row.zero_excluded_orgs)}
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums opacity-75 whitespace-nowrap">
                {fmt(row.undigitized_orgs)}
                {row.is_known_only && (
                  <span className="block text-[10px] font-sans" style={{ color: 'var(--text-secondary)' }}>
                    (未データ化/未紐付)
                  </span>
                )}
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums font-semibold whitespace-nowrap">
                {row.coverage_rate.toFixed(1)}%
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums whitespace-nowrap">
                {fmt(row.digitized_orgs)}{' '}
                <span className="text-[11px]">
                  (<span className="text-emerald-500" title="総括表一致（内訳検算済）">{fmt(row.matched_orgs)}</span> /{' '}
                  <span className="text-violet-500" title="原本記載ミス（総括表不一致から分離）">{fmt(row.source_error_orgs ?? 0)}</span> /{' '}
                  <span className="text-amber-500" title="総括表不一致（内訳差異あり）">{fmt(row.adjusting_orgs)}</span>)
                </span>
              </td>
              <td
                className={`py-2.5 px-2 text-right font-mono tabular-nums whitespace-nowrap ${
                  row.adjusting_rate === 0 ? 'text-emerald-500 font-semibold' : ''
                }`}
              >
                {row.adjusting_rate.toFixed(1)}%
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums whitespace-nowrap">
                {fmt(row.reconcil_total_pairs)}{' '}
                <span className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  (
                  <span className="text-emerald-500" title="一致">
                    {fmt(row.reconcil_matched_pairs)}
                  </span>{' '}
                  /{' '}
                  <span title="法定基準差（5万円以下）">
                    {fmt(row.reconcil_below_50k_pairs)}
                  </span>{' '}
                  /{' '}
                  <span title="科目差（党費・年会費等の明細非記載科目）">
                    {fmt(row.reconcil_account_asymmetry_pairs ?? 0)}
                  </span>{' '}
                  /{' '}
                  <span title="名義差（関係議員個人・関係別団体名義での同額一致計上）">
                    {fmt(row.reconcil_cross_entity_pairs ?? 0)}
                  </span>{' '}
                  /{' '}
                  <span
                    className={row.reconcil_actionable_pairs === 0 ? 'text-emerald-500' : 'text-amber-500'}
                    title="要解消（非一致内訳 4 区分計）"
                  >
                    {fmt(row.reconcil_actionable_pairs)}
                  </span>
                  )
                </span>
              </td>
              <td className="py-2.5 px-2 text-right font-mono tabular-nums whitespace-nowrap">
                <span className="text-[11px]">
                  <span title="金額不一致">{fmt(row.reconcil_amount_mismatch)}</span> /{' '}
                  <span title="片側漏れ（OCR誤読疑い含む）">{fmt(row.reconcil_omission_suspect)}</span> /{' '}
                  <span title="未データ化（相手先がカタログ未データ化に一致）">{fmt(row.reconcil_undigitized ?? 0)}</span> /{' '}
                  <span title="相手先欠落（未収載・名寄せ外・解散等）">{fmt(row.reconcil_counterparty_missing)}</span>
                </span>
              </td>
              <td className="py-2.5 pl-2 text-[11px] whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                {(() => {
                  const hasUnlistedSplit =
                    row.unlisted_actionable_orgs != null || row.unlisted_non_actionable_orgs != null;
                  if (!hasUnlistedSplit) return row.phase_label;
                  const basePhase = row.phase_label.replace(/（(?:カタログ外未収載|未収載)[^）]*）$/, '');
                  const uAct = row.unlisted_actionable_orgs ?? 0;
                  const uNonAct = row.unlisted_non_actionable_orgs ?? 0;
                  return (
                    <>
                      <div>{basePhase}</div>
                      {(uAct > 0 || uNonAct > 0) && (
                        <div className="mt-0.5 text-[10px] leading-tight">
                          <span>未収載: </span>
                          <span
                            className={`font-mono tabular-nums font-semibold ${
                              uAct === 0 ? 'text-emerald-500' : 'text-amber-500'
                            }`}
                            title="要解消ペアあり（5万円超の相手先欠落等）"
                          >
                            要対応 {fmt(uAct)}
                          </span>
                          {uNonAct > 0 && (
                            <>
                              {' / '}
                              <span
                                className="font-mono tabular-nums opacity-75"
                                title="法定基準差（5万円以下）・科目差・名義差により現行突合ルール上で要解消ペア 0 件の未収載取引先（任意記載や 5 万円ちょうどの支出等で相手先報告書に記載される場合あり）"
                              >
                                5万円以下等 {fmt(uNonAct)}
                              </span>
                            </>
                          )}
                        </div>
                      )}
                    </>
                  );
                })()}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
};

export const DataQualityView: React.FC<DataQualityViewProps> = ({
  years,
  fiscalYear,
  theme,
  onChangeFiscalYear,
  onToggleTheme,
  onNavigate,
}) => {
  const [data, setData] = useState<DataQualityPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [prefSort, setPrefSort] = useState<PrefSortMode>('code_asc');
  const [headerCollapsed, setHeaderCollapsed] = useHeaderCollapsed();

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchDataQuality(fiscalYear, controller.signal)
      .then((payload) => {
        if (controller.signal.aborted) return;
        setData(payload);
        setLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setError(err instanceof Error ? err.message : 'データ品質データの読み込みに失敗しました');
        setLoading(false);
      });
    return () => controller.abort();
  }, [fiscalYear]);

  const sortedPrefRows = useMemo(() => {
    const rows = data?.coverage_by_prefecture ? [...data.coverage_by_prefecture] : [];
    rows.sort((a, b) => {
      if (prefSort === 'rate_desc') {
        return (b.processed_rate - a.processed_rate) || (b.processed_orgs - a.processed_orgs) || a.key.localeCompare(b.key);
      }
      if (prefSort === 'rate_asc') {
        return (a.processed_rate - b.processed_rate) || (b.total_orgs - a.total_orgs) || a.key.localeCompare(b.key);
      }
      if (prefSort === 'total_desc') {
        return (b.total_orgs - a.total_orgs) || (b.processed_rate - a.processed_rate) || a.key.localeCompare(b.key);
      }
      return a.key.localeCompare(b.key);
    });
    return rows;
  }, [data, prefSort]);

  const summary = data?.coverage_summary ?? null;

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
                        データ品質・データ化状況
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
                <RouteNav activeRoute="quality" onNavigate={onNavigate} />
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

      <main className="max-w-7xl mx-auto px-4 py-6 flex flex-col gap-6 pb-12">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight">データ品質・データ化状況</h1>
            <p className="text-xs mt-1 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              {data?.fiscal_year_label ? `${data.fiscal_year_label}分` : fiscalYear} 政治資金収支報告書の全政治団体を対象に、データ化状態（データ化済［総括表一致（内訳検算済）・原本記載ミス・総括表不一致（内訳差異あり）］／データ化対象外（収支ともに0円）／未データ化）を集計しています。処理済率 ＝（データ化済 ＋ 対象外0円）÷ 総団体数。
              <br />
              ※「総括表一致／総括表不一致」は、報告書（その2・その13）における「本年の収入・支出」と「収入内訳・支出内訳の合計」の一致のみを判定した指標です。個別明細行（その5/7/14/15/16）の読取精度や団体間突合の正確性を保証するものではありません。
            </p>
          </div>
          {data?.generated_at && (
            <span
              className="px-2.5 py-1 rounded-full text-[11px] border shrink-0"
              style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
            >
              集計日時: {formatGeneratedAt(data.generated_at)}
            </span>
          )}
        </div>

        {loading && (
          <div className="py-16 flex items-center justify-center gap-2.5 text-sm opacity-80">
            <Loader2 className="w-5 h-5 animate-spin" />
            <span>データ品質指標を読み込み中...</span>
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-400">
            {error}
          </div>
        )}

        {!loading && !error && data && summary && (
          <>
            {/* KPI 4 Cards (政治団体数ベース) */}
            <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  総政治団体数
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums">
                  {summary.total_orgs.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-70 ml-1">団体</span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  処理済率（データ化済＋0円対象外）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums text-sky-400">
                  {summary.processed_rate.toFixed(1)}%
                  <span className="text-[11px] font-normal ml-1.5" style={{ color: 'var(--text-secondary)' }}>
                    ({summary.processed_orgs.toLocaleString('ja-JP')}団体)
                  </span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  総括表一致（内訳検算済）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums text-emerald-400">
                  {summary.matched_orgs.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-80 ml-1">
                    (データ化済の {pctOf(summary.matched_orgs, summary.digitized_orgs)}%)
                  </span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  総括表不一致（内訳差異あり）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums text-amber-400">
                  {summary.adjusting_orgs.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-80 ml-1">
                    (データ化済の {pctOf(summary.adjusting_orgs, summary.digitized_orgs)}%)
                  </span>
                </div>
              </div>
            </section>

            {/* Overall 4-Segment Progress Bar */}
            <section
              className="rounded-2xl border p-4 shadow-sm flex flex-col gap-2"
              style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex flex-wrap items-center justify-between text-xs gap-2">
                <span className="font-semibold">全政治団体のデータ化状況</span>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] tabular-nums">
                  <span className="inline-flex items-center gap-1.5 text-emerald-400">
                    <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500/85 inline-block" />
                    総括表一致 {summary.matched_orgs.toLocaleString('ja-JP')} ({pctOf(summary.matched_orgs, summary.total_orgs)}%)
                  </span>
                  {(summary.source_error_orgs ?? 0) > 0 && (
                    <span className="inline-flex items-center gap-1.5 text-violet-400">
                      <span className="w-2.5 h-2.5 rounded-sm bg-violet-500/85 inline-block" />
                      原本記載ミス {(summary.source_error_orgs ?? 0).toLocaleString('ja-JP')} ({pctOf(summary.source_error_orgs ?? 0, summary.total_orgs)}%)
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1.5 text-amber-400">
                    <span className="w-2.5 h-2.5 rounded-sm bg-amber-500/90 inline-block" />
                    総括表不一致 {summary.adjusting_orgs.toLocaleString('ja-JP')} ({pctOf(summary.adjusting_orgs, summary.total_orgs)}%)
                  </span>
                  <span className="inline-flex items-center gap-1.5 text-slate-400">
                    <span className="w-2.5 h-2.5 rounded-sm bg-slate-400/75 inline-block" />
                    対象外(0円) {summary.zero_excluded_orgs.toLocaleString('ja-JP')} ({pctOf(summary.zero_excluded_orgs, summary.total_orgs)}%)
                  </span>
                  <span className="inline-flex items-center gap-1.5 opacity-75">
                    <span className="w-2.5 h-2.5 rounded-sm inline-block border" style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)' }} />
                    未データ化 {summary.undigitized_orgs.toLocaleString('ja-JP')} ({pctOf(summary.undigitized_orgs, summary.total_orgs)}%)
                  </span>
                </div>
              </div>
              <CoverageBar row={summary} heightClass="h-4" />
            </section>

            {/* 0. 属性別・優先順位別 データ整備状況 Matrix */}
            {data.priority_matrix && data.priority_matrix.length > 0 && (
              <PriorityMatrixTable rows={data.priority_matrix} />
            )}

            {/* 0b. 優先順位別 データ整備状況の時系列推移 */}
            {data.priority_matrix_history && data.priority_matrix_history.length > 0 && (
              <PriorityMatrixTrendChart history={data.priority_matrix_history} />
            )}

            {/* 0c. MECE 4区分 積み上げ面グラフ（品質階層別） */}
            {data.mece_history && data.mece_history.length > 0 && (
              <MeceStackedAreaChart history={data.mece_history} />
            )}

            {/* 1. 団体区分別 */}
            <CoverageTable
              title="団体区分別"
              subtitle="自治体ページの掲載区分・公式名簿に基づき全政治団体を重複なく分類（複数分冊 PDF は 1 団体に名寄せ）"
              rows={data.coverage_by_category || []}
              totalRow={summary}
            />

            {/* 2. 属性別 */}
            <CoverageTable
              title="属性別"
              subtitle="資金管理団体・国会議員関係政治団体それぞれの該当団体数（上記 4 区分と重複します）"
              rows={data.coverage_by_attribute || []}
            />

            {/* 2b. 原本記載ミス一覧 */}
            {data.source_error_items && data.source_error_items.length > 0 && (
              <section
                id="source-error-items-section"
                className="rounded-2xl border p-5 shadow-sm overflow-x-auto"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="mb-3">
                  <h2 className="text-sm font-bold text-violet-500 dark:text-violet-300">
                    原本記載ミス（公開原本上の記載不整合）: {data.source_error_items.length.toLocaleString('ja-JP')} 件
                  </h2>
                  <p className="text-[11px] mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                    原本 PDF の目視確認により、システム側の読取誤りではなく公開原本自体に記載不整合・添付欠落が確認された報告書です。原本記載値をそのまま収録し、「総括表不一致」から分離しています。
                  </p>
                </div>
                <table className="w-full min-w-[680px] border-collapse text-xs">
                  <thead>
                    <tr className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                      <th className="py-1.5 pr-3 text-left font-medium">政治団体名</th>
                      <th className="py-1.5 px-2 text-left font-medium">区分</th>
                      <th className="py-1.5 px-2 text-right font-medium">原本差額</th>
                      <th className="py-1.5 pl-3 text-left font-medium">確認内容</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.source_error_items.map((item) => (
                      <tr key={item.report_uid} className="border-t" style={{ borderColor: 'var(--border-color)' }}>
                        <td className="py-2 pr-3 font-medium whitespace-nowrap">
                          {item.org_name}
                          <span className="ml-1.5 text-[10px] font-mono opacity-60">u{item.report_uid}</span>
                        </td>
                        <td className="py-2 px-2 whitespace-nowrap opacity-80">{item.org_category}</td>
                        <td className="py-2 px-2 text-right font-mono tabular-nums text-violet-400 whitespace-nowrap">
                          ¥{item.diff_amount.toLocaleString('ja-JP')}
                        </td>
                        <td className="py-2 pl-3 text-[11px] leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                          {item.note}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            {/* Mismatch Type & Diff Magnitude */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              <div
                className="rounded-2xl border p-5 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <h2 className="text-sm font-bold mb-1">収支別 不一致内訳</h2>
                <p className="text-[11px] mb-4" style={{ color: 'var(--text-secondary)' }}>
                  総括表不一致 {data.summary.org_adjusting.toLocaleString('ja-JP')} 団体における差異の発生箇所
                </p>
                <div className="flex flex-col gap-3">
                  {[
                    { label: '収入のみ不一致', count: data.by_mismatch_type.income_only, color: 'bg-sky-500' },
                    { label: '支出のみ不一致', count: data.by_mismatch_type.expense_only, color: 'bg-rose-500' },
                    { label: '収入・支出の両方不一致', count: data.by_mismatch_type.both, color: 'bg-amber-500' },
                  ].map((item) => {
                    const pct = data.summary.org_adjusting > 0
                      ? ((item.count / data.summary.org_adjusting) * 100).toFixed(1)
                      : '0.0';
                    return (
                      <div key={item.label} className="flex flex-col gap-1">
                        <div className="flex justify-between text-xs">
                          <span>{item.label}</span>
                          <span className="font-mono tabular-nums">
                            {item.count.toLocaleString('ja-JP')}団体 ({pct}%)
                          </span>
                        </div>
                        <div className="h-2.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                          <div className={`h-full ${item.color}`} style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div
                className="rounded-2xl border p-5 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <h2 className="text-sm font-bold mb-1">最大乖離額帯別</h2>
                <p className="text-[11px] mb-4" style={{ color: 'var(--text-secondary)' }}>
                  総括表不一致団体の収入・支出における最大差額（絶対値）の分布
                </p>
                <div className="flex flex-col gap-3">
                  {data.by_diff_bucket.map((b) => (
                    <div key={b.label} className="flex flex-col gap-1">
                      <div className="flex justify-between text-xs">
                        <span>{b.label}</span>
                        <span className="font-mono tabular-nums">
                          {b.count.toLocaleString('ja-JP')}団体 ({b.share_rate.toFixed(1)}%)
                        </span>
                      </div>
                      <div className="h-2.5 rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                        <div className="h-full bg-amber-500/85" style={{ width: `${b.share_rate.toFixed(1)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* 3. 総務省および都道府県別 */}
            <CoverageTable
              title={`総務省および都道府県別（${data.fiscal_year_label}）`}
              subtitle="総務省＋47都道府県の政治団体数ベースデータ化状況"
              rows={sortedPrefRows}
              totalRow={{ ...summary, key: 'pref_total', label: '合計（総務省＋47都道府県）' }}
              headerRight={
                <label className="inline-flex items-center gap-1.5 text-xs">
                  <span style={{ color: 'var(--text-secondary)' }}>並び順:</span>
                  <select
                    value={prefSort}
                    onChange={(e) => setPrefSort(e.target.value as PrefSortMode)}
                    className="px-2 py-1 rounded-lg border text-xs cursor-pointer"
                    style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)', color: 'var(--text-primary)' }}
                    aria-label="総務省および都道府県別の並び順"
                  >
                    <option value="code_asc">コード順（総務省・北→南）</option>
                    <option value="rate_desc">処理済率 高い順</option>
                    <option value="rate_asc">処理済率 低い順</option>
                    <option value="total_desc">総団体数 多い順</option>
                  </select>
                </label>
              }
            />

            {/* Methodology / Explanation Card */}
            <section
              className="rounded-2xl border p-5 shadow-sm flex flex-col gap-3"
              style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex items-center gap-2">
                <Info className="w-4 h-4 text-blue-400 shrink-0" />
                <h2 className="text-sm font-bold">「総括表不一致」「対象外（0円）」の定義と改善アプローチ</h2>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    1. 総括表の整合判定基準
                  </h3>
                  <p>
                    収支報告書「その2（収支の状況）」の<strong>本年の収入額</strong>と収入内訳9項目の合計、および「その13（支出の状況）」等の<strong>支出総額</strong>と経常経費・政治活動費の合計を比較し、1円以上の差異がある場合に「総括表不一致」と表示しています。なお、本指標は総括表とカテゴリ内訳合計の一致のみを判定しており、個別明細行（その5/7/14/15/16）や団体間突合の正確性を保証するものではありません。原本 PDF 目視により公開原本自体の空欄・添付欠落等の記載不整合が確定した案件は「原本記載ミス」として分離表示しています。
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    2. 対象外（0円）と処理済率
                  </h3>
                  <p>
                    収入・支出ともに0円の団体は資金フロー可視化の対象外としてスキップしています。処理済率は <strong>（データ化済 ＋ 対象外0円）÷ 総団体数</strong> で算出しています。
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    3. 改善の進め方
                  </h3>
                  <p>
                    団体名は自治体ページのテキスト情報を採用し、収支金額は推測補完を行わず、①決定的パーサー・恒等式検算の改善、②原本 PDF 目視に基づく確定値補正の順に精度を向上させています。
                  </p>
                </div>
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
};
