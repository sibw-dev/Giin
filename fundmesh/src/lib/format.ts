import type { EdgeType, GraphEdgeRow, GraphNodeRow, NodeType } from '../types/graph';

export function formatYen(amount: number | null | undefined): string {
  const n = Number(amount) || 0;
  if (n === 0) return '0円';
  return `${Math.round(n).toLocaleString('ja-JP')}円`;
}

export function formatYenCompact(amount: number | null | undefined): string {
  const n = Number(amount) || 0;
  if (n >= 100_000_000) {
    return `${(n / 100_000_000).toFixed(2)}億円`;
  }
  if (n >= 10_000) {
    return `${Math.round(n / 10_000).toLocaleString('ja-JP')}万円`;
  }
  return `${Math.round(n).toLocaleString('ja-JP')}円`;
}

export function isPartyHqNode(
  node: (Pick<GraphNodeRow, 'node_type'> & Partial<Pick<GraphNodeRow, 'org_category' | 'is_party_hq'>>) | null | undefined
): boolean {
  if (!node) return false;
  if (node.is_party_hq !== undefined) {
    return Number(node.is_party_hq) === 1;
  }
  return node.node_type === 'party' && (node.org_category === '政党' || !node.org_category);
}

export function hasSubmittedReport(
  node: (Pick<GraphNodeRow, 'node_type'> & Partial<Pick<GraphNodeRow, 'org_category' | 'has_report'>>) | null | undefined
): boolean {
  if (!node) return false;
  if (node.has_report !== undefined) {
    return Number(node.has_report) === 1;
  }
  return (node.node_type === 'party' || node.node_type === 'organization') && node.org_category !== '政治団体';
}

export function getNodeTypeLabel(type: NodeType, orgCategory?: string): string {
  switch (type) {
    case 'party':
    case 'organization':
      return '政治団体';
    case 'politician':
      return '公職者（候補者）';
    case 'corp':
      return orgCategory === '政治団体' ? '政治団体' : '法人・団体';
    case 'individual':
      return '個人';
    case 'other_income':
      return 'その他の収入';
    case 'other_expense':
      return 'その他の支出';
    default:
      return type;
  }
}

export function formatNodeSubline(
  node: Partial<GraphNodeRow> & Pick<GraphNodeRow, 'node_type'>
): string {
  const pref = formatPrefectureDisplay(node.prefecture);
  if (
    node.node_type === 'party' ||
    node.node_type === 'organization' ||
    (node.node_type === 'corp' && node.org_category === '政治団体')
  ) {
    if (hasSubmittedReport(node)) {
      return [node.org_category, pref].filter(Boolean).join(' / ');
    }
    if (node.org_category && node.org_category !== '政治団体') {
      return [node.org_category, '報告書未提出', pref].filter(Boolean).join(' / ');
    }
    return ['報告書未提出', pref].filter(Boolean).join(' / ');
  }
  if (node.node_type === 'politician') {
    const baseCat = (node.org_category || '').trim() || '国会議員';
    const inc = (node.incumbency_status || '').trim() || (node.diet_member_id ? 'incumbent' : '');
    const catLabel =
      inc === 'incumbent'
        ? `${baseCat}（現職）`
        : inc === 'candidate'
          ? `${baseCat}（候補者）`
          : baseCat;
    const rawDetail = (node.house || node.occupation || '').trim();
    const officeDetail = rawDetail === baseCat ? '' : rawDetail;
    return [catLabel, officeDetail, pref].filter(Boolean).join(' / ');
  }
  if (node.node_type === 'corp') {
    return [pref].filter(Boolean).join(' / ');
  }
  if (node.node_type === 'individual') {
    return [pref, (node.occupation || '').trim()].filter(Boolean).join(' / ');
  }
  return [node.org_category, pref].filter(Boolean).join(' / ');
}

export function getEdgeTypeLabel(type: EdgeType): string {
  switch (type) {
    case 'income':
      return '収入（寄附等）';
    case 'expense':
      return '支出（交付金・支出）';
    case 'affiliation':
      return '所属・関係紐づけ';
    default:
      return type;
  }
}

export function getEdgeColor(type: EdgeType, theme: 'dark' | 'light'): string {
  if (type === 'income') {
    return theme === 'dark' ? '#38bdf8' : '#0284c7';
  }
  if (type === 'expense') {
    return theme === 'dark' ? '#fb7185' : '#e11d48';
  }
  return theme === 'dark' ? 'rgba(148, 163, 184, 0.35)' : 'rgba(100, 116, 139, 0.35)';
}

export function getEdgeSize(amount: number, type: EdgeType): number {
  if (type === 'affiliation') return 0.5;
  if (amount <= 0) return 0.3;
  return Math.max(0.3, Math.min(1.2, 0.3 + (Math.log10(Math.max(1000, amount)) - 3) * 0.15));
}

const PARTY_FORMAL_NAMES: Record<string, string> = {
  自民: '自由民主党',
  立憲: '立憲民主党',
  維新: '日本維新の会',
  国民: '国民民主党',
  公明: '公明党',
  参政: '参政党',
  みらい: 'チームみらい',
  共産: '日本共産党',
  いのち: 'いのちの党（旧・れいわ新選組）',
  社民: '社会民主党',
  保守: '日本保守党',
  中道: '中道改革連合',
  民主改革の会: '民主改革の会',
  沖縄: '沖縄の風',
  無所属: '無所属',
};

export function getPartyFormalName(partyName: string): string {
  const key = (partyName || '').trim();
  return PARTY_FORMAL_NAMES[key] ?? key;
}

export function formatPrefectureDisplay(prefecture: string | null | undefined): string {
  const trimmed = (prefecture || '').trim();
  return trimmed === '総務省' ? '全国' : trimmed;
}

/** 国税庁 13 桁法人番号（先頭チェックディジット含む）の妥当性を検証する。 */
export function isValidCorporateNumber(value: string | null | undefined): boolean {
  const s = (value || '').trim();
  if (!/^[1-9]\d{12}$/.test(s)) return false;
  let total = 0;
  for (let i = 0; i < 12; i++) {
    const ch = Number(s[12 - i]);
    const weight = i % 2 === 0 ? 1 : 2;
    total += ch * weight;
  }
  const expectedCheckDigit = 9 - (total % 9);
  return Number(s[0]) === expectedCheckDigit;
}

/** 法人番号が特定されている法人ノード向けの国税庁法人番号公表サイト URL を返す。 */
export function getNtaCorporateUrl(
  nodeId: string | null | undefined,
  nodeType?: string | null
): string | null {
  if (nodeType && nodeType !== 'corp') return null;
  const s = (nodeId || '').trim();
  if (!isValidCorporateNumber(s)) return null;
  return `https://www.houjin-bangou.nta.go.jp/henkorireki-johoto.html?selHouzinNo=${s}`;
}

export function isSafeHttpUrl(url: string | null | undefined): url is string {
  return Boolean(url && /^https?:\/\//i.test(url.trim()));
}

/** 自身の収支報告書PDFを持つノードか判定する。 */
export function hasOwnReportPdf(
  node: Pick<GraphNodeRow, 'has_report'> | null | undefined
): boolean {
  return Boolean(node && Number(node.has_report) === 1);
}

/** 相手ノードが政治団体・政党かどうか判定する（突合アイコン表示対象）。 */
export function isPoliticalOrgPeer(
  node: (Pick<GraphNodeRow, 'node_type'> & Partial<Pick<GraphNodeRow, 'org_category'>>) | null | undefined
): boolean {
  if (!node) return false;
  return (
    node.node_type === 'party' ||
    node.node_type === 'organization' ||
    (node.node_type === 'corp' && node.org_category === '政治団体')
  );
}

/**
 * 主な収入元・主な支出先の各行に出典PDFリンクを表示すべきか判定する。
 * - 自身の報告書を持たないノード（法人・個人・政治家・未提出団体等）: 有効なURLがあれば全行表示
 * - 自身の報告書を持つノード: 自団体の出典PDFと異なる行のみ表示
 */
export function shouldShowRowSourcePdfLink(
  node: Pick<GraphNodeRow, 'has_report' | 'source_pdf_url' | 'source_pdf_name'>,
  edge: Pick<GraphEdgeRow, 'source_pdf_url' | 'source_pdf_name'>
): boolean {
  const edgeUrl = (edge.source_pdf_url || '').trim();
  if (!isSafeHttpUrl(edgeUrl)) return false;
  if (!hasOwnReportPdf(node)) return true;

  const nodeUrl = (node.source_pdf_url || '').trim();
  if (nodeUrl) {
    return edgeUrl !== nodeUrl;
  }
  const nodeName = (node.source_pdf_name || '').trim();
  if (nodeName) {
    return (edge.source_pdf_name || '').trim() !== nodeName;
  }
  return true;
}

/**
 * 行右端の「□の中に↗」で開くべき出典 PDF URL を返す。
 * - 双方記載 / 相手側のみ記載で counterparty_pdf_url が有効な場合: 相手団体 PDF URL
 * - それ以外: shouldShowRowSourcePdfLink() が true なら edge.source_pdf_url
 */
export function getRowSourcePdfUrl(
  node: Pick<GraphNodeRow, 'has_report' | 'source_pdf_url' | 'source_pdf_name'>,
  edge: Pick<GraphEdgeRow, 'source_pdf_url' | 'source_pdf_name' | 'reconcile_status' | 'counterparty_pdf_url'>
): string | null {
  if (
    (edge.reconcile_status === 'both_matched' ||
      edge.reconcile_status === 'both_mismatch' ||
      edge.reconcile_status === 'counterparty_only') &&
    isSafeHttpUrl(edge.counterparty_pdf_url)
  ) {
    return edge.counterparty_pdf_url.trim();
  }
  if (shouldShowRowSourcePdfLink(node, edge)) {
    return edge.source_pdf_url.trim();
  }
  return null;
}

/** 時系列スナップショットの X 軸ラベルを [日付行, サブ行(Drop番号等)] に分割する。 */
export function splitSnapshotXAxisLabel(label: string): [string, string | null] {
  const trimmed = (label || '').trim();
  const parenMatch = trimmed.match(/^(\d{1,2}\/\d{1,2})\s*[（(]([^）)]+)[）)]$/);
  if (parenMatch) {
    return [parenMatch[1], parenMatch[2].trim()];
  }
  const spaceMatch = trimmed.match(/^(\d{1,2}\/\d{1,2})\s+(.+)$/);
  if (spaceMatch) {
    return [spaceMatch[1], spaceMatch[2].trim()];
  }
  return [trimmed, null];
}
