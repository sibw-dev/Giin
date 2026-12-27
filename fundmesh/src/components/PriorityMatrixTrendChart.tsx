import React, { useMemo, useState } from 'react';
import { TrendingDown, TrendingUp } from 'lucide-react';
import type {
  QualityPriorityMatrixHistoryRow,
  QualityPriorityMatrixHistorySnapshot,
} from '../types/graph';
import { splitSnapshotXAxisLabel } from '../lib/format';

type TrendMetricKey =
  | 'adjusting_rate'
  | 'coverage_rate'
  | 'matched_orgs'
  | 'reconcil_matched_pairs'
  | 'reconcil_actionable_pairs'
  | 'reconcil_resolved_rate';

interface MetricConfig {
  key: TrendMetricKey;
  label: string;
  unit: '%' | '団体' | 'ペア';
  directionHint: string;
  formulaHint: string;
  lowerIsBetter: boolean;
  isPairMetric: boolean;
  fixedMax?: number;
  highlightRanks: number[];
}

const METRIC_OPTIONS: MetricConfig[] = [
  {
    key: 'adjusting_rate',
    label: '総括表不一致率 (%)',
    unit: '%',
    directionHint: '低いほど良好 ↓',
    formulaHint: '総括表不一致 ÷ データ化済（原本記載ミス除外）',
    lowerIsBetter: true,
    isPairMetric: false,
    fixedMax: 60,
    highlightRanks: [3, 4, 6, 8],
  },
  {
    key: 'coverage_rate',
    label: 'カバー率 (%)',
    unit: '%',
    directionHint: '高いほど良好 ↑',
    formulaHint: '（データ化済 ＋ 0円除外）÷ 総団体数',
    lowerIsBetter: false,
    isPairMetric: false,
    fixedMax: 100,
    highlightRanks: [5, 6, 7, 8],
  },
  {
    key: 'matched_orgs',
    label: '総括表一致団体数',
    unit: '団体',
    directionHint: '高いほど良好 ↑',
    formulaHint: '総括表（その2・その13）で内訳合計と0円完全一致した団体数（原本記載ミスは別集計）',
    lowerIsBetter: false,
    isPairMetric: false,
    highlightRanks: [3, 4, 6, 8],
  },
  {
    key: 'reconcil_matched_pairs',
    label: '突合一致ペア数',
    unit: 'ペア',
    directionHint: '高いほど良好 ↑',
    formulaHint: '団体間突合 5区分 MECE の「一致」ペア数',
    lowerIsBetter: false,
    isPairMetric: true,
    highlightRanks: [1, 3, 4, 5],
  },
  {
    key: 'reconcil_actionable_pairs',
    label: '要解消ペア数',
    unit: 'ペア',
    directionHint: '低いほど良好 ↓',
    formulaHint: '非一致4内訳計（金額不一致＋片側漏れ＋未データ化＋相手先欠落）／法定基準差・科目差・名義差除外',
    lowerIsBetter: true,
    isPairMetric: true,
    highlightRanks: [1, 3, 4, 5],
  },
  {
    key: 'reconcil_resolved_rate',
    label: '突合解消率 (%)',
    unit: '%',
    directionHint: '高いほど良好 ↑',
    formulaHint: '（一致 ＋ 法定基準差 ＋ 科目差 ＋ 名義差）÷ 全ペア数',
    lowerIsBetter: false,
    isPairMetric: true,
    fixedMax: 100,
    highlightRanks: [1, 2, 3, 4],
  },
];

const PRIORITY_STYLE: Record<number, { color: string; shortLabel: string }> = {
  1: { color: '#ef4444', shortLabel: 'P1 政党' },
  2: { color: '#ec4899', shortLabel: 'P2 政治資金団体' },
  3: { color: '#3b82f6', shortLabel: 'P3 国会議員関係' },
  4: { color: '#f59e0b', shortLabel: 'P4 政党の支部' },
  5: { color: '#8b5cf6', shortLabel: 'P5 1〜4取引先' },
  6: { color: '#10b981', shortLabel: 'P6 資金管理' },
  7: { color: '#06b6d4', shortLabel: 'P7 その他(総務省)' },
  8: { color: '#f97316', shortLabel: 'P8 その他(都道府県)' },
};

const ALL_RANKS = [1, 2, 3, 4, 5, 6, 7, 8];
const DEFAULT_ACTIVE_RANKS = [3, 4, 5, 6, 7, 8];

function isCountMetric(metric: TrendMetricKey): boolean {
  return (
    metric === 'matched_orgs' ||
    metric === 'reconcil_matched_pairs' ||
    metric === 'reconcil_actionable_pairs'
  );
}

function getMetricValue(
  row: QualityPriorityMatrixHistoryRow,
  metric: TrendMetricKey
): number | null {
  if (metric === 'reconcil_resolved_rate') {
    const total = Number(row.reconcil_total_pairs || 0);
    if (total <= 0) return null;
    const resolved = total - Number(row.reconcil_actionable_pairs || 0);
    return Math.round((resolved / total) * 1000) / 10;
  }
  return Number(row[metric]);
}

function formatValue(val: number, metric: TrendMetricKey): string {
  const cfg = METRIC_OPTIONS.find((m) => m.key === metric);
  if (isCountMetric(metric)) {
    return `${Math.round(val).toLocaleString('ja-JP')}${cfg?.unit ?? ''}`;
  }
  return `${val.toFixed(1)}%`;
}

function formatDelta(delta: number, metric: TrendMetricKey): string {
  if (Math.abs(delta) < 0.05) {
    return isCountMetric(metric) ? '±0' : '±0.0pt';
  }
  const sign = delta > 0 ? '+' : '';
  if (isCountMetric(metric)) {
    return `${sign}${Math.round(delta).toLocaleString('ja-JP')}`;
  }
  return `${sign}${delta.toFixed(1)}pt`;
}

const fmtInt = (n: number) => n.toLocaleString('ja-JP');

export const PriorityMatrixTrendChart: React.FC<{
  history: QualityPriorityMatrixHistorySnapshot[];
}> = ({ history }) => {
  const [metric, setMetric] = useState<TrendMetricKey>('adjusting_rate');
  const [activeRanks, setActiveRanks] = useState<number[]>(DEFAULT_ACTIVE_RANKS);
  const [selectedIdx, setSelectedIdx] = useState<number>(() => Math.max(0, history.length - 1));

  const metricCfg = useMemo(
    () => METRIC_OPTIONS.find((m) => m.key === metric) ?? METRIC_OPTIONS[0],
    [metric]
  );

  const safeIdx = Math.min(Math.max(0, selectedIdx), Math.max(0, history.length - 1));

  const seriesByRank = useMemo(() => {
    const map = new Map<number, (number | null)[]>();
    for (const r of ALL_RANKS) {
      map.set(
        r,
        history.map((snap) => {
          const row = snap.rows.find((x) => x.priority_rank === r);
          return row ? getMetricValue(row, metric) : null;
        })
      );
    }
    return map;
  }, [history, metric]);

  const yMax = useMemo(() => {
    if (metricCfg.fixedMax != null) {
      let maxVal = 0;
      for (const r of activeRanks) {
        for (const v of seriesByRank.get(r) || []) {
          if (v != null && v > maxVal) maxVal = v;
        }
      }
      if (metric === 'adjusting_rate') {
        return Math.max(20, Math.min(100, Math.ceil((maxVal + 5) / 10) * 10));
      }
      return metricCfg.fixedMax;
    }
    let maxVal = 100;
    for (const r of activeRanks) {
      for (const v of seriesByRank.get(r) || []) {
        if (v != null && v > maxVal) maxVal = v;
      }
    }
    return Math.ceil((maxVal * 1.1) / 500) * 500;
  }, [activeRanks, metric, metricCfg.fixedMax, seriesByRank]);

  const toggleRank = (rank: number) => {
    setActiveRanks((prev) => {
      if (prev.includes(rank)) {
        return prev.length > 1 ? prev.filter((r) => r !== rank) : prev;
      }
      return [...prev, rank].sort((a, b) => a - b);
    });
  };

  if (history.length === 0) return null;

  // Chart layout constants (SVG coordinate space)
  const W = 880;
  const H = 316;
  const PAD_L = 64;
  const PAD_R = 58;
  const PAD_T = 22;
  const PAD_B = 50;
  const innerW = W - PAD_L - PAD_R;
  const innerH = H - PAD_T - PAD_B;

  const xForIdx = (i: number) =>
    history.length <= 1 ? PAD_L + innerW / 2 : PAD_L + (i / (history.length - 1)) * innerW;

  const yForVal = (v: number) => {
    const clamped = Math.max(0, Math.min(yMax, v));
    return PAD_T + innerH - (clamped / (yMax || 1)) * innerH;
  };

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => yMax * t);
  const firstSnap = history[0];
  const lastSnap = history[history.length - 1];
  const activeSnap = history[safeIdx];
  const prevSnap = safeIdx > 0 ? history[safeIdx - 1] : null;

  return (
    <section
      id="priority-matrix-trend-section"
      className="rounded-2xl border p-5 shadow-sm"
      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
    >
      {/* Header & Metric Tabs */}
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div>
          <h2 className="text-sm font-bold flex items-center gap-2">
            {metricCfg.lowerIsBetter ? (
              <TrendingDown className="w-4 h-4 text-emerald-500" />
            ) : (
              <TrendingUp className="w-4 h-4 text-emerald-500" />
            )}
            優先順位別 データ整備状況の推移（時系列）
          </h2>
          <p className="text-[11px] mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
            {firstSnap.label} 〜 {lastSnap.label}（{history.length} 時点 / {metricCfg.directionHint}）
            <span className="ml-2">定義: {metricCfg.formulaHint}</span>
          </p>
        </div>

        <div
          className="inline-flex flex-wrap rounded-lg border overflow-hidden text-xs font-medium"
          style={{ borderColor: 'var(--border-color)' }}
          role="tablist"
          aria-label="推移指標切替"
        >
          {METRIC_OPTIONS.map((opt) => {
            const active = metric === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setMetric(opt.key)}
                className={`px-2.5 py-1.5 cursor-pointer transition-colors whitespace-nowrap ${
                  active ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/15'
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Key Delta Summary Pills */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5 mb-4">
        {metricCfg.highlightRanks.map((rank) => {
          const vals = seriesByRank.get(rank) || [];
          const v0 = vals[0];
          const vLast = vals[vals.length - 1];
          const delta = v0 != null && vLast != null ? vLast - v0 : 0;
          const isImproved = metricCfg.lowerIsBetter ? delta < -0.05 : delta > 0.05;
          const isWorse = metricCfg.lowerIsBetter ? delta > 0.05 : delta < -0.05;
          const st = PRIORITY_STYLE[rank];
          return (
            <div
              key={rank}
              className="rounded-xl border px-3 py-2"
              style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)' }}
            >
              <div className="flex items-center gap-1.5 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: st.color }} />
                <span className="truncate">{st.shortLabel}</span>
              </div>
              <div className="flex items-baseline justify-between gap-2 mt-1">
                <span className="font-mono text-xs tabular-nums">
                  {v0 != null ? formatValue(v0, metric) : '—'} →{' '}
                  <strong>{vLast != null ? formatValue(vLast, metric) : '—'}</strong>
                </span>
                <span
                  className={`font-mono text-[11px] font-semibold tabular-nums ${
                    isImproved ? 'text-emerald-500' : isWorse ? 'text-amber-500' : 'opacity-60'
                  }`}
                >
                  {formatDelta(delta, metric)}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Priority Toggle Chips */}
      <div className="flex flex-wrap items-center gap-1.5 mb-3">
        {ALL_RANKS.map((rank) => {
          const active = activeRanks.includes(rank);
          const st = PRIORITY_STYLE[rank];
          return (
            <button
              key={rank}
              type="button"
              onClick={() => toggleRank(rank)}
              aria-pressed={active}
              className={`px-2.5 py-1 rounded-full border text-[11px] inline-flex items-center gap-1.5 cursor-pointer transition-opacity ${
                active ? 'opacity-100 font-medium' : 'opacity-45 hover:opacity-75'
              }`}
              style={{
                borderColor: active ? st.color : 'var(--border-color)',
                backgroundColor: active ? 'var(--bg-subtle)' : 'transparent',
              }}
            >
              <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: st.color }} />
              {st.shortLabel}
            </button>
          );
        })}
        <div className="ml-auto inline-flex items-center gap-1 text-[11px]">
          <button
            type="button"
            onClick={() => setActiveRanks(DEFAULT_ACTIVE_RANKS)}
            className="px-2 py-0.5 rounded border hover:bg-slate-500/15 cursor-pointer"
            style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
          >
            P3〜P8
          </button>
          <button
            type="button"
            onClick={() => setActiveRanks(ALL_RANKS)}
            className="px-2 py-0.5 rounded border hover:bg-slate-500/15 cursor-pointer"
            style={{ borderColor: 'var(--border-color)', color: 'var(--text-secondary)' }}
          >
            すべて
          </button>
        </div>
      </div>

      {/* Responsive SVG Multi-Line Chart */}
      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full min-w-[560px] h-auto block select-none"
          role="img"
          aria-label={`優先順位別 ${metricCfg.label} 時系列グラフ`}
        >
          {/* Horizontal grid lines & Y-axis labels */}
          {yTicks.map((tv) => {
            const y = yForVal(tv);
            return (
              <g key={tv}>
                <line
                  x1={PAD_L}
                  y1={y}
                  x2={W - PAD_R}
                  y2={y}
                  stroke="currentColor"
                  strokeOpacity={0.12}
                  strokeDasharray={tv === 0 ? undefined : '4 4'}
                />
                <text
                  x={PAD_L - 8}
                  y={y + 4}
                  textAnchor="end"
                  fontSize="11"
                  fill="currentColor"
                  opacity={0.65}
                >
                  {isCountMetric(metric)
                    ? Math.round(tv).toLocaleString('ja-JP')
                    : `${Math.round(tv)}%`}
                </text>
              </g>
            );
          })}

          {/* Selected snapshot vertical guide line */}
          <line
            x1={xForIdx(safeIdx)}
            y1={PAD_T}
            x2={xForIdx(safeIdx)}
            y2={PAD_T + innerH}
            stroke="#3b82f6"
            strokeOpacity={0.45}
            strokeWidth={1.5}
            strokeDasharray="3 3"
          />

          {/* Series lines & data points */}
          {ALL_RANKS.filter((r) => activeRanks.includes(r)).map((rank) => {
            const st = PRIORITY_STYLE[rank];
            const vals = seriesByRank.get(rank) || [];
            const pts = vals
              .map((v, i) => (v == null ? null : { i, x: xForIdx(i), y: yForVal(v), v }))
              .filter((p): p is { i: number; x: number; y: number; v: number } => p !== null);
            if (pts.length === 0) return null;
            const pathD = pts.map((p, k) => `${k === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
            return (
              <g key={rank}>
                <path
                  d={pathD}
                  fill="none"
                  stroke={st.color}
                  strokeWidth={2.25}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
                {pts.map((p) => {
                  const isSel = p.i === safeIdx;
                  return (
                    <circle
                      key={p.i}
                      cx={p.x}
                      cy={p.y}
                      r={isSel ? 5 : 3.2}
                      fill={st.color}
                      stroke={isSel ? '#ffffff' : 'transparent'}
                      strokeWidth={isSel ? 1.5 : 0}
                    />
                  );
                })}
              </g>
            );
          })}

          {/* X-axis labels */}
          {history.map((snap, i) => {
            const x = xForIdx(i);
            const isSel = i === safeIdx;
            const [dateLine, subLine] = splitSnapshotXAxisLabel(snap.label);
            return (
              <text
                key={snap.snapshot_id}
                x={x}
                y={PAD_T + innerH + 18}
                textAnchor="middle"
                fontSize="11"
                fontWeight={isSel ? 700 : 400}
                fill="currentColor"
                opacity={isSel ? 1 : 0.7}
              >
                <tspan x={x} dy="0">{dateLine}</tspan>
                {subLine && (
                  <tspan x={x} dy="14" fontSize="10" opacity={isSel ? 0.95 : 0.75}>
                    {subLine}
                  </tspan>
                )}
              </text>
            );
          })}

          {/* Interactive hit columns for hover / click */}
          {history.map((snap, i) => {
            const colW = history.length <= 1 ? innerW : innerW / (history.length - 1);
            const x = xForIdx(i) - colW / 2;
            return (
              <rect
                key={`hit-${snap.snapshot_id}`}
                x={Math.max(PAD_L - 12, x)}
                y={PAD_T}
                width={colW}
                height={innerH + 34}
                fill="transparent"
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setSelectedIdx(i)}
                onClick={() => setSelectedIdx(i)}
              />
            );
          })}
        </svg>
      </div>

      {/* Selected Snapshot Detail Strip */}
      <div
        className="mt-3 rounded-xl border p-3"
        style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
          <span className="text-xs font-bold">選択時点: {activeSnap.label}</span>
          <span className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            {prevSnap ? `前回（${prevSnap.label}）比の変化を表示` : '初回スナップショット（基準時点）'}
          </span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 text-[11px]">
          {ALL_RANKS.filter((r) => activeRanks.includes(r)).map((rank) => {
            const st = PRIORITY_STYLE[rank];
            const row = activeSnap.rows.find((x) => x.priority_rank === rank);
            const pRow = prevSnap?.rows.find((x) => x.priority_rank === rank);
            const curVal = row ? getMetricValue(row, metric) : null;
            const prevVal = pRow ? getMetricValue(pRow, metric) : null;
            const delta = curVal != null && prevVal != null ? curVal - prevVal : null;
            const isImproved = delta != null && (metricCfg.lowerIsBetter ? delta < -0.05 : delta > 0.05);
            const isWorse = delta != null && (metricCfg.lowerIsBetter ? delta > 0.05 : delta < -0.05);
            const hasFiveBucket =
              row != null &&
              (row.reconcil_account_asymmetry_pairs != null || row.reconcil_cross_entity_pairs != null);
            const hasFourSub =
              row != null &&
              row.reconcil_amount_mismatch != null &&
              row.reconcil_omission_suspect != null &&
              row.reconcil_counterparty_missing != null;
            const legacyNonActionable =
              row != null
                ? Math.max(
                    0,
                    Number(row.reconcil_total_pairs || 0) -
                      Number(row.reconcil_matched_pairs || 0) -
                      Number(row.reconcil_actionable_pairs || 0)
                  )
                : 0;
            return (
              <div
                key={rank}
                className="rounded-lg border px-2.5 py-1.5 min-w-0"
                style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
              >
                <div className="flex items-center justify-between gap-1.5 min-w-0">
                  <span className="inline-flex items-center gap-1.5 truncate">
                    <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: st.color }} />
                    <span className="truncate font-medium">{st.shortLabel}</span>
                  </span>
                  <span className="font-mono tabular-nums shrink-0">
                    <strong>{curVal != null ? formatValue(curVal, metric) : '—'}</strong>
                    {delta != null && (
                      <span
                        className={`ml-1 ${
                          isImproved ? 'text-emerald-500' : isWorse ? 'text-amber-500' : 'opacity-60'
                        }`}
                      >
                        ({formatDelta(delta, metric)})
                      </span>
                    )}
                  </span>
                </div>
                {row && !metricCfg.isPairMetric && (
                  <div
                    className="mt-1 text-[10px] font-mono tabular-nums truncate"
                    style={{ color: 'var(--text-secondary)' }}
                    title="データ化済内訳（総括表一致 / 原本ミス / 総括表不一致）"
                  >
                    総括表一致 <span className="text-emerald-500">{fmtInt(row.matched_orgs)}</span> / 原本ミス{' '}
                    <span className="text-violet-500">{fmtInt(row.source_error_orgs ?? 0)}</span> / 総括表不一致{' '}
                    <span className="text-amber-500">{fmtInt(row.adjusting_orgs)}</span>
                  </div>
                )}
                {row && metricCfg.isPairMetric && (
                  <div
                    className="mt-1 space-y-0.5 text-[10px] font-mono tabular-nums"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    {hasFiveBucket ? (
                      <div className="truncate" title="5区分 MECE（一致 / 法定 / 科目 / 名義 / 要解消）">
                        一致 <span className="text-emerald-500">{fmtInt(row.reconcil_matched_pairs)}</span> / 法定{' '}
                        {fmtInt(row.reconcil_below_50k_pairs ?? 0)} / 科目{' '}
                        {fmtInt(row.reconcil_account_asymmetry_pairs ?? 0)} / 名義{' '}
                        {fmtInt(row.reconcil_cross_entity_pairs ?? 0)} / 要解消{' '}
                        <span className={row.reconcil_actionable_pairs === 0 ? 'text-emerald-500' : 'text-amber-500'}>
                          {fmtInt(row.reconcil_actionable_pairs)}
                        </span>
                      </div>
                    ) : (
                      <div className="truncate" title="旧スナップショット（5区分内訳未記録）">
                        一致 <span className="text-emerald-500">{fmtInt(row.reconcil_matched_pairs)}</span> / 非要解消差{' '}
                        {fmtInt(legacyNonActionable)} / 要解消{' '}
                        <span className={row.reconcil_actionable_pairs === 0 ? 'text-emerald-500' : 'text-amber-500'}>
                          {fmtInt(row.reconcil_actionable_pairs)}
                        </span>
                      </div>
                    )}
                    {hasFourSub && (
                      <div className="truncate" title="非一致内訳 4区分 MECE（金額 / 漏れ / 未データ / 欠落）">
                        内訳[金額 {fmtInt(row.reconcil_amount_mismatch ?? 0)}・漏れ{' '}
                        {fmtInt(row.reconcil_omission_suspect ?? 0)}・未データ{' '}
                        {fmtInt(row.reconcil_undigitized ?? 0)}・欠落{' '}
                        {fmtInt(row.reconcil_counterparty_missing ?? 0)}]
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
};
