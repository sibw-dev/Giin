import React, { useMemo, useState } from 'react';
import { Layers } from 'lucide-react';
import type { QualityMeceHistoryRow, QualityMeceHistorySnapshot } from '../types/graph';
import { splitSnapshotXAxisLabel } from '../lib/format';

type ScaleMode = 'count' | 'percent';
type TierKey =
  | 'verified_full'
  | 'matched_no_unmatch'
  | 'matched_has_unmatch'
  | 'source_error'
  | 'adjusting'
  | 'zero_excluded'
  | 'undigitized';

const TIERS_STACK_ORDER: { key: TierKey; label: string; shortLabel: string; sampleHex: string }[] = [
  { key: 'verified_full', label: '総括表一致・突合ペア一致・要解消なし', shortLabel: '突合ペア一致＆要解消なし', sampleHex: '#1e3a8a' },
  { key: 'matched_no_unmatch', label: '総括表一致・要解消なし（法定基準差・科目差・名義差のみ）', shortLabel: '要解消アンマッチなし', sampleHex: '#1d4ed8' },
  { key: 'matched_has_unmatch', label: '総括表一致（突合残あり）', shortLabel: '総括表一致・突合残', sampleHex: '#3b82f6' },
  { key: 'source_error', label: '原本記載ミス', shortLabel: '原本記載ミス', sampleHex: '#7c3aed' },
  { key: 'adjusting', label: '総括表不一致', shortLabel: '総括表不一致', sampleHex: '#60a5fa' },
  { key: 'zero_excluded', label: '0円除外', shortLabel: '0円除外', sampleHex: '#93c5fd' },
  { key: 'undigitized', label: '未データ化', shortLabel: '未データ化', sampleHex: '#dbeafe' },
];

// Category color ramps: darkest = highest integrity (verified_full) -> lightest = undigitized
const CATEGORY_PALETTES: Record<string, Record<TierKey, string>> = {
  party: {
    verified_full: '#7f1d1d',
    matched_no_unmatch: '#991b1b',
    matched_has_unmatch: '#dc2626',
    source_error: '#7c3aed',
    adjusting: '#f87171',
    zero_excluded: '#fca5a5',
    undigitized: '#fee2e2',
  },
  political_fund_org: {
    verified_full: '#4c1d95',
    matched_no_unmatch: '#6d28d9',
    matched_has_unmatch: '#8b5cf6',
    source_error: '#7c3aed',
    adjusting: '#a78bfa',
    zero_excluded: '#c4b5fd',
    undigitized: '#ede9fe',
  },
  party_branch: {
    verified_full: '#1e3a8a',
    matched_no_unmatch: '#1d4ed8',
    matched_has_unmatch: '#3b82f6',
    source_error: '#7c3aed',
    adjusting: '#60a5fa',
    zero_excluded: '#93c5fd',
    undigitized: '#dbeafe',
  },
  other_org: {
    verified_full: '#064e3b',
    matched_no_unmatch: '#047857',
    matched_has_unmatch: '#10b981',
    source_error: '#7c3aed',
    adjusting: '#34d399',
    zero_excluded: '#6ee7b7',
    undigitized: '#d1fae5',
  },
};

const CATEGORY_OPTIONS: { key: string; label: string }[] = [
  { key: 'all', label: 'MECE 4区分すべて' },
  { key: 'party', label: '政党' },
  { key: 'political_fund_org', label: '政治資金団体' },
  { key: 'party_branch', label: '政党の支部' },
  { key: 'other_org', label: 'その他の政治団体' },
];

interface LayerDef {
  id: string;
  catKey: string;
  catLabel: string;
  tierKey: TierKey;
  tierLabel: string;
  color: string;
  values: number[];
}

export const MeceStackedAreaChart: React.FC<{
  history: QualityMeceHistorySnapshot[];
}> = ({ history }) => {
  const [scaleMode, setScaleMode] = useState<ScaleMode>('count');
  const [catFilter, setCatFilter] = useState<string>('all');
  const [includeUndigitized, setIncludeUndigitized] = useState<boolean>(true);
  const [selectedIdx, setSelectedIdx] = useState<number>(() => Math.max(0, history.length - 1));

  const safeIdx = Math.min(Math.max(0, selectedIdx), Math.max(0, history.length - 1));

  const visibleCats = useMemo(() => {
    const base = CATEGORY_OPTIONS.filter((c) => c.key !== 'all');
    if (catFilter === 'all') return base;
    return base.filter((c) => c.key === catFilter);
  }, [catFilter]);

  const activeTiers = useMemo(
    () => (includeUndigitized ? TIERS_STACK_ORDER : TIERS_STACK_ORDER.filter((t) => t.key !== 'undigitized')),
    [includeUndigitized]
  );

  // Build stacked bands (bottom -> top)
  const { layers, totals, yMax } = useMemo(() => {
    const built: LayerDef[] = [];
    for (const cat of visibleCats) {
      const pal = CATEGORY_PALETTES[cat.key] || CATEGORY_PALETTES.other_org;
      for (const tier of activeTiers) {
        const vals = history.map((snap) => {
          const row = snap.rows.find((r) => r.key === cat.key);
          return row ? Number(row[tier.key] || 0) : 0;
        });
        if (vals.every((v) => v === 0)) continue;
        built.push({
          id: `${cat.key}__${tier.key}`,
          catKey: cat.key,
          catLabel: cat.label,
          tierKey: tier.key,
          tierLabel: tier.label,
          color: pal[tier.key],
          values: vals,
        });
      }
    }
    const snapTotals = history.map((_, i) => built.reduce((acc, l) => acc + l.values[i], 0));
    const maxCount = Math.max(1, ...snapTotals);
    return {
      layers: built,
      totals: snapTotals,
      yMax: scaleMode === 'percent' ? 100 : maxCount,
    };
  }, [activeTiers, history, scaleMode, visibleCats]);

  if (history.length === 0) return null;

  const W = 880;
  const H = 336;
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

  // Cumulative baseline arrays for smooth stacked polygons
  const cumulative: number[][] = [];
  const running = new Array<number>(history.length).fill(0);
  const polygons = layers.map((layer) => {
    const y0 = running.map((base, i) => {
      const den = totals[i] || 1;
      return scaleMode === 'percent' ? (base / den) * 100 : base;
    });
    const y1 = running.map((base, i) => {
      const next = base + layer.values[i];
      running[i] = next;
      const den = totals[i] || 1;
      return scaleMode === 'percent' ? (next / den) * 100 : next;
    });
    cumulative.push(y1);
    const upper = y1.map((val, i) => `${i === 0 ? 'M' : 'L'} ${xForIdx(i).toFixed(1)} ${yForVal(val).toFixed(1)}`).join(' ');
    const lower = [...y0]
      .reverse()
      .map((val, revI) => {
        const i = y0.length - 1 - revI;
        return `L ${xForIdx(i).toFixed(1)} ${yForVal(val).toFixed(1)}`;
      })
      .join(' ');
    return { layer, d: `${upper} ${lower} Z` };
  });

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => yMax * t);
  const activeSnap = history[safeIdx];
  const activeCatRows: QualityMeceHistoryRow[] = visibleCats
    .map((c) => activeSnap.rows.find((r) => r.key === c.key))
    .filter((r): r is QualityMeceHistoryRow => r !== undefined);

  const fmt = (n: number) => n.toLocaleString('ja-JP');

  return (
    <section
      id="mece-stacked-area-section"
      className="rounded-2xl border p-5 shadow-sm"
      style={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)' }}
    >
      {/* Header & Scale Toggle */}
      <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
        <div>
          <h2 className="text-sm font-bold flex items-center gap-2">
            <Layers className="w-4 h-4 text-blue-500" />
            MECE 4区分 積み上げ面グラフ（品質階層別）
          </h2>
          <p className="text-[11px] mt-0.5 leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
            全政治団体を重複なく 4 区分に積み上げ、区分内でも品質が高いほど<strong>濃い色</strong>（総括表一致・突合ペア一致・要解消なし）で表示しています。
            <span className="ml-1">※団体間突合の細分化は Drop 143 以降の実測値。</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className="inline-flex rounded-lg border overflow-hidden text-xs font-medium"
            style={{ borderColor: 'var(--border-color)' }}
            role="tablist"
            aria-label="積み上げ面グラフ表示切替"
          >
            <button
              type="button"
              role="tab"
              aria-selected={scaleMode === 'count'}
              onClick={() => setScaleMode('count')}
              className={`px-3 py-1.5 cursor-pointer ${scaleMode === 'count' ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/15'}`}
            >
              実数 (団体数)
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={scaleMode === 'percent'}
              onClick={() => setScaleMode('percent')}
              className={`px-3 py-1.5 cursor-pointer ${scaleMode === 'percent' ? 'bg-blue-600 text-white' : 'hover:bg-slate-500/15'}`}
            >
              構成比 (%)
            </button>
          </div>
          <label
            className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border cursor-pointer select-none"
            style={{ borderColor: 'var(--border-color)', backgroundColor: 'var(--bg-subtle)' }}
          >
            <input
              type="checkbox"
              checked={includeUndigitized}
              onChange={(e) => setIncludeUndigitized(e.target.checked)}
              className="accent-blue-600"
            />
            未データ化を含める
          </label>
        </div>
      </div>

      {/* Category Filter Chips */}
      <div className="flex flex-wrap items-center gap-1.5 mb-3">
        {CATEGORY_OPTIONS.map((opt) => {
          const active = catFilter === opt.key;
          const swatch = opt.key !== 'all' ? CATEGORY_PALETTES[opt.key]?.matched_has_unmatch : undefined;
          return (
            <button
              key={opt.key}
              type="button"
              onClick={() => setCatFilter(opt.key)}
              aria-pressed={active}
              className={`px-2.5 py-1 rounded-full border text-[11px] inline-flex items-center gap-1.5 cursor-pointer ${
                active ? 'font-semibold ring-1 ring-blue-500/60' : 'opacity-70 hover:opacity-100'
              }`}
              style={{
                borderColor: active ? '#3b82f6' : 'var(--border-color)',
                backgroundColor: active ? 'var(--bg-subtle)' : 'transparent',
              }}
            >
              {swatch && <span className="w-2 h-2 rounded-sm shrink-0" style={{ backgroundColor: swatch }} />}
              {opt.label}
            </button>
          );
        })}
      </div>

      {/* Shade Legend (Dark -> Light) */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] mb-3" style={{ color: 'var(--text-secondary)' }}>
        <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>濃淡凡例（濃＝高品質）:</span>
        {activeTiers.map((t) => (
          <span key={t.key} className="inline-flex items-center gap-1">
            <span
              className="w-3 h-2.5 rounded-sm inline-block border border-black/15"
              style={{ backgroundColor: CATEGORY_PALETTES[catFilter !== 'all' ? catFilter : 'party_branch'][t.key] }}
            />
            {t.shortLabel}
          </span>
        ))}
      </div>

      {/* SVG Stacked Area Chart */}
      <div className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full min-w-[560px] h-auto block select-none"
          role="img"
          aria-label={`MECE 4区分 積み上げ面グラフ（${scaleMode === 'percent' ? '構成比' : '実数'}）`}
        >
          {/* Grid lines */}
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
                <text x={PAD_L - 8} y={y + 4} textAnchor="end" fontSize="11" fill="currentColor" opacity={0.65}>
                  {scaleMode === 'percent' ? `${Math.round(tv)}%` : Math.round(tv).toLocaleString('ja-JP')}
                </text>
              </g>
            );
          })}

          {/* Stacked Area Polygons */}
          {polygons.map(({ layer, d }) => (
            <path key={layer.id} d={d} fill={layer.color} fillOpacity={0.95} stroke={layer.color} strokeWidth={0.5} />
          ))}

          {/* Selected snapshot vertical guide line */}
          <line
            x1={xForIdx(safeIdx)}
            y1={PAD_T}
            x2={xForIdx(safeIdx)}
            y2={PAD_T + innerH}
            stroke="#0f172a"
            strokeOpacity={0.55}
            strokeWidth={1.5}
            strokeDasharray="3 3"
          />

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

          {/* Interactive hit columns */}
          {history.map((snap, i) => {
            const colW = history.length <= 1 ? innerW : innerW / (history.length - 1);
            const x = xForIdx(i) - colW / 2;
            return (
              <rect
                key={`mece-hit-${snap.snapshot_id}`}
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

      {/* Selected Snapshot Breakdown Table */}
      <div
        className="mt-3 rounded-xl border p-3 overflow-x-auto"
        style={{ backgroundColor: 'var(--bg-subtle)', borderColor: 'var(--border-color)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
          <span className="text-xs font-bold">選択時点の内訳: {activeSnap.label}</span>
          <span className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            表示合計: <strong className="font-mono">{fmt(totals[safeIdx])}</strong> 団体
          </span>
        </div>
        <table className="w-full min-w-[680px] border-collapse text-[11px]">
          <thead>
            <tr style={{ color: 'var(--text-secondary)' }}>
              <th className="py-1 pr-2 text-left font-medium">区分</th>
              <th className="py-1 px-2 text-right font-medium">突合ペア一致＆要解消なし</th>
              <th className="py-1 px-2 text-right font-medium">要解消なし</th>
              <th className="py-1 px-2 text-right font-medium">総括表一致・突合残</th>
              <th className="py-1 px-2 text-right font-medium">原本記載ミス</th>
              <th className="py-1 px-2 text-right font-medium">総括表不一致</th>
              <th className="py-1 px-2 text-right font-medium">0円除外</th>
              <th className="py-1 px-2 text-right font-medium">未データ化</th>
              <th className="py-1 pl-2 text-right font-medium">合計</th>
            </tr>
          </thead>
          <tbody>
            {activeCatRows.map((r) => {
              const pal = CATEGORY_PALETTES[r.key] || CATEGORY_PALETTES.other_org;
              return (
                <tr key={r.key} className="border-t" style={{ borderColor: 'var(--border-color)' }}>
                  <td className="py-1.5 pr-2 font-medium whitespace-nowrap">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-2.5 h-2.5 rounded-sm inline-block" style={{ backgroundColor: pal.matched_has_unmatch }} />
                      {r.label}
                    </span>
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums font-bold">
                    {r.has_reconcil_split ? fmt(r.verified_full) : '—'}
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums font-semibold">
                    {r.has_reconcil_split ? fmt(r.matched_no_unmatch) : '—'}
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums">{fmt(r.matched_has_unmatch)}</td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums text-violet-400">{fmt(r.source_error ?? 0)}</td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums">{fmt(r.adjusting)}</td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums opacity-75">{fmt(r.zero_excluded)}</td>
                  <td className="py-1.5 px-2 text-right font-mono tabular-nums opacity-65">{fmt(r.undigitized)}</td>
                  <td className="py-1.5 pl-2 text-right font-mono tabular-nums font-bold">{fmt(r.total_orgs)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
};
