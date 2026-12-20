import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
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
  QualityBreakdownRow,
  ThemeMode,
} from '../types/graph';
import { fetchDataQuality } from '../lib/api';
import { RouteNav } from './RouteNav';

interface DataQualityViewProps {
  years: MetaYear[];
  fiscalYear: string;
  theme: ThemeMode;
  onChangeFiscalYear: (fy: string) => void;
  onToggleTheme: () => void;
  onNavigate: (route: AppRoute, search?: string) => void;
}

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

const BreakdownTable: React.FC<{
  title: string;
  subtitle?: string;
  rows: QualityBreakdownRow[];
  totalRow?: QualityBreakdownRow;
  highlightFirst?: boolean;
}> = ({ title, subtitle, rows, totalRow, highlightFirst }) => {
  const renderRow = (row: QualityBreakdownRow, isTotal = false, isHighlight = false) => {
    const matchedRate = row.total > 0 ? ((row.matched / row.total) * 100).toFixed(1) : '0.0';
    return (
      <tr
        key={row.label}
        className={`border-t text-xs ${isTotal ? 'font-bold' : ''} ${
          isHighlight ? 'bg-emerald-500/10' : ''
        }`}
        style={{ borderColor: 'var(--border-color)' }}
      >
        <td className="py-2.5 pr-3">
          <div className="flex items-center gap-1.5">
            <span>{row.label}</span>
            {isHighlight && row.adjusting === 0 && (
              <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/20 text-emerald-400">
                <CheckCircle2 className="w-2.5 h-2.5" />
                完全一致
              </span>
            )}
          </div>
        </td>
        <td className="py-2.5 px-2 text-right font-mono tabular-nums">{row.total.toLocaleString('ja-JP')}</td>
        <td className="py-2.5 px-2 text-right font-mono tabular-nums text-emerald-400">{row.matched.toLocaleString('ja-JP')}</td>
        <td className="py-2.5 px-2 text-right font-mono tabular-nums text-amber-400">{row.adjusting.toLocaleString('ja-JP')}</td>
        <td className="py-2.5 pl-3 w-44">
          <div className="flex items-center gap-2">
            <div className="flex-1 h-2 rounded-full overflow-hidden flex" style={{ backgroundColor: 'var(--bg-subtle)' }}>
              <div className="bg-emerald-500/80" style={{ width: `${matchedRate}%` }} />
              <div className="bg-amber-500/90" style={{ width: `${row.adjusting_rate.toFixed(1)}%` }} />
            </div>
            <span className="w-12 text-right font-mono text-[11px] tabular-nums">
              {row.adjusting_rate.toFixed(1)}%
            </span>
          </div>
        </td>
      </tr>
    );
  };

  return (
    <div
      className="rounded-2xl border p-5 shadow-sm overflow-x-auto"
      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
    >
      <div className="mb-3">
        <h2 className="text-sm font-bold">{title}</h2>
        {subtitle && (
          <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
            {subtitle}
          </p>
        )}
      </div>
      <table className="w-full min-w-[480px] border-collapse">
        <thead>
          <tr className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            <th className="py-1.5 pr-3 text-left font-medium">区分</th>
            <th className="py-1.5 px-2 text-right font-medium">総団体数</th>
            <th className="py-1.5 px-2 text-right font-medium">一致</th>
            <th className="py-1.5 px-2 text-right font-medium">データ調整中</th>
            <th className="py-1.5 pl-3 text-right font-medium">調整中割合</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, idx) => renderRow(r, false, Boolean(highlightFirst && idx === 0)))}
          {totalRow && renderRow(totalRow, true, false)}
        </tbody>
      </table>
    </div>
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

  const totalRow: QualityBreakdownRow | undefined = data
    ? {
        label: '合計',
        total: data.summary.org_total,
        matched: data.summary.org_matched,
        adjusting: data.summary.org_adjusting,
        adjusting_rate: data.summary.org_adjusting_rate,
      }
    : undefined;

  const matchedOrgRate = data && data.summary.org_total > 0
    ? ((data.summary.org_matched / data.summary.org_total) * 100).toFixed(1)
    : '0.0';

  return (
    <div className="w-screen h-screen overflow-y-auto" style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--text-primary)' }}>
      {/* Shared Top Bar */}
      <header
        className="sticky top-0 z-30 glass-panel border-b px-4 py-2.5 shadow-sm"
        style={{ borderColor: 'var(--border-color)' }}
      >
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <a
              href="/"
              onClick={(e) => {
                if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
                e.preventDefault();
                onNavigate('flow');
              }}
              className="flex items-center gap-2.5 shrink-0"
            >
              <div className="w-8 h-8 rounded-lg bg-blue-600 text-white flex items-center justify-center shadow">
                <Network className="w-4 h-4" />
              </div>
              <div>
                <div className="font-bold text-sm leading-tight tracking-tight">
                  政治資金フロー可視化ツール
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  データ品質・収支整合状況
                </div>
              </div>
            </a>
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
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-6 flex flex-col gap-6 pb-12">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold tracking-tight">データ品質・収支整合状況</h1>
            <p className="text-xs mt-1 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
              {data?.fiscal_year_label ? `${data.fiscal_year_label}分` : fiscalYear} 政治資金収支報告書の「その2（収支の状況）」における本年収入額・支出総額と、各カテゴリ別内訳合計の一致状況を集計しています。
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

        {!loading && !error && data && (
          <>
            {/* KPI Summary Cards */}
            <section className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  対象政治団体数
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums">
                  {data.summary.org_total.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-70 ml-1">団体</span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  収支一致（調整不要）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums text-emerald-400">
                  {data.summary.org_matched.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-80 ml-1">({matchedOrgRate}%)</span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  データ調整中（差異あり）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums text-amber-400">
                  {data.summary.org_adjusting.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-80 ml-1">({data.summary.org_adjusting_rate.toFixed(1)}%)</span>
                </div>
              </div>

              <div
                className="rounded-2xl border p-4 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                  0円完全一致（報告書単位）
                </div>
                <div className="text-xl font-bold mt-1 tabular-nums">
                  {data.summary.report_exact_match.toLocaleString('ja-JP')}
                  <span className="text-xs font-normal opacity-70 ml-1">
                    / {data.summary.report_total.toLocaleString('ja-JP')} ({data.summary.report_exact_match_rate.toFixed(1)}%)
                  </span>
                </div>
              </div>
            </section>

            {/* Overall Progress Bar */}
            <section
              className="rounded-2xl border p-4 shadow-sm flex flex-col gap-2"
              style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex flex-wrap items-center justify-between text-xs gap-2">
                <span className="font-semibold">全政治団体における収支整合率</span>
                <div className="flex items-center gap-4 text-[11px] tabular-nums">
                  <span className="inline-flex items-center gap-1.5 text-emerald-400">
                    <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500/80 inline-block" />
                    一致 {matchedOrgRate}%
                  </span>
                  <span className="inline-flex items-center gap-1.5 text-amber-400">
                    <span className="w-2.5 h-2.5 rounded-sm bg-amber-500/90 inline-block" />
                    データ調整中 {data.summary.org_adjusting_rate.toFixed(1)}%
                  </span>
                </div>
              </div>
              <div className="h-4 rounded-full overflow-hidden flex" style={{ backgroundColor: 'var(--bg-subtle)' }}>
                <div className="bg-emerald-500/80 transition-all" style={{ width: `${matchedOrgRate}%` }} />
                <div className="bg-amber-500/90 transition-all" style={{ width: `${data.summary.org_adjusting_rate.toFixed(1)}%` }} />
              </div>
            </section>

            {/* Breakdown Tables */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              <BreakdownTable
                title="団体区分（MECE 4区分）別"
                subtitle="全政治団体を重複なく4区分に分類した整合状況"
                rows={data.by_category}
                totalRow={totalRow}
              />

              <BreakdownTable
                title="資金管理団体 × 国会議員関係政治団体 クロス"
                subtitle="最優先対象（資金管理団体かつ国会議員関係政治団体）から重点的に検算・補正を実施"
                rows={data.by_flag_cross}
                totalRow={totalRow}
                highlightFirst
              />
            </div>

            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              <BreakdownTable
                title="属性フラグ別"
                subtitle="資金管理団体・国会議員関係政治団体それぞれの有無別内訳"
                rows={[
                  data.by_flags.fund_management_1,
                  data.by_flags.fund_management_0,
                  data.by_flags.diet_related_1,
                  data.by_flags.diet_related_0,
                ]}
              />

              <BreakdownTable
                title="国会議員関係政治団体 号数区分（law_clause）別"
                subtitle="国会議員関係政治団体に該当する団体の号数区分ごとの整合状況"
                rows={data.by_law_clause}
              />
            </div>

            {/* Mismatch Type & Diff Magnitude */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
              <div
                className="rounded-2xl border p-5 shadow-sm"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <h2 className="text-sm font-bold mb-1">収支別 不一致内訳</h2>
                <p className="text-[11px] mb-4" style={{ color: 'var(--text-secondary)' }}>
                  データ調整中 {data.summary.org_adjusting.toLocaleString('ja-JP')} 団体における差異の発生箇所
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
                  データ調整中団体の収入・支出における最大差額（絶対値）の分布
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

            {/* Methodology / Explanation Card */}
            <section
              className="rounded-2xl border p-5 shadow-sm flex flex-col gap-3"
              style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex items-center gap-2">
                <Info className="w-4 h-4 text-blue-400 shrink-0" />
                <h2 className="text-sm font-bold">「データ調整中」の定義と改善アプローチ</h2>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    1. 判定基準
                  </h3>
                  <p>
                    収支報告書「その2（収支の状況）」に記載された<strong>本年の収入額</strong>と収入内訳9項目の合計、および<strong>支出総額</strong>と経常経費・政治活動費の合計を比較し、1円以上の差異がある場合に「データ調整中」と表示しています。
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    2. 主な差異要因
                  </h3>
                  <p>
                    自治体公表 PDF のスキャン品質、手書き文字や縦書き・罫線の折り返しによる OCR 認識誤差、複数枚にまたがる報告書の様式差異などが主な原因です。
                  </p>
                </div>
                <div>
                  <h3 className="font-semibold mb-1" style={{ color: 'var(--text-primary)' }}>
                    3. 改善の進め方
                  </h3>
                  <p>
                    推測による数値補完は行わず、①決定的パーサー・恒等式検算の改善、②原本 PDF 目視に基づく確定値補正の順に、政党本部・資金管理団体・国会議員関係政治団体から優先的に精度を向上させています。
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
