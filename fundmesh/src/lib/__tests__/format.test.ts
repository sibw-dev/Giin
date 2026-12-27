import { describe, expect, it } from 'vitest';
import {
  formatNodeSubline,
  formatPrefectureDisplay,
  formatYen,
  formatYenCompact,
  getEdgeColor,
  getEdgeSize,
  getNodeTypeLabel,
  getNtaCorporateUrl,
  getRowSourcePdfUrl,
  hasOwnReportPdf,
  hasSubmittedReport,
  isPartyHqNode,
  isPoliticalOrgPeer,
  isSafeHttpUrl,
  isValidCorporateNumber,
  shouldShowRowSourcePdfLink,
  splitSnapshotXAxisLabel,
} from '../format';

describe('FundMesh formatting helpers', () => {
  it('formats yen and compact yen cleanly', () => {
    expect(formatYen(1458640907)).toBe('1,458,640,907円');
    expect(formatYen(0)).toBe('0円');
    expect(formatYenCompact(1458640907)).toBe('14.59億円');
    expect(formatYenCompact(500000)).toBe('50万円');
    expect(formatYenCompact(5000)).toBe('5,000円');
  });

  it('returns 4-bucket labels and edge colors for income and expense', () => {
    expect(getNodeTypeLabel('party')).toBe('政治団体');
    expect(getNodeTypeLabel('organization')).toBe('政治団体');
    expect(getNodeTypeLabel('politician')).toBe('公職者（候補者）');
    expect(getNodeTypeLabel('corp')).toBe('法人・団体');
    expect(getNodeTypeLabel('corp', '政治団体')).toBe('政治団体');
    expect(getNodeTypeLabel('individual')).toBe('個人');
    expect(getEdgeColor('income', 'dark')).not.toBe(getEdgeColor('expense', 'dark'));
    expect(getEdgeSize(100_000_000, 'income')).toBeGreaterThan(getEdgeSize(10_000, 'income'));
    expect(getEdgeSize(1_000_000_000, 'income')).toBeLessThanOrEqual(1.2);
    expect(getEdgeSize(10_000, 'expense')).toBeGreaterThanOrEqual(0.3);
  });

  it('distinguishes party HQ hubs, submitted reports, and formats 3rd-line sublines', () => {
    expect(isPartyHqNode({ node_type: 'party', org_category: '政党', is_party_hq: 1 })).toBe(true);
    expect(isPartyHqNode({ node_type: 'party', org_category: '政党の支部', is_party_hq: 0 })).toBe(false);
    expect(hasSubmittedReport({ node_type: 'party', org_category: '政党の支部', has_report: 1 })).toBe(true);
    expect(hasSubmittedReport({ node_type: 'organization', org_category: '政治団体', has_report: 0 })).toBe(false);

    expect(
      formatNodeSubline({ node_type: 'party', org_category: '政党', prefecture: '総務省', has_report: 1 })
    ).toBe('政党 / 全国');
    expect(
      formatNodeSubline({ node_type: 'party', org_category: '政党の支部', prefecture: '奈良県', has_report: 1 })
    ).toBe('政党の支部 / 奈良県');
    expect(
      formatNodeSubline({ node_type: 'organization', org_category: '政治団体', prefecture: '熊本県', has_report: 0 })
    ).toBe('報告書未提出 / 熊本県');
    expect(
      formatNodeSubline({ node_type: 'party', org_category: '政党', prefecture: '', has_report: 0, is_party_hq: 1 })
    ).toBe('政党 / 報告書未提出');
    expect(
      formatNodeSubline({
        node_type: 'politician',
        org_category: '国会議員',
        incumbency_status: 'incumbent',
        house: '衆議院',
        prefecture: '奈良県',
      })
    ).toBe('国会議員（現職） / 衆議院 / 奈良県');
    expect(
      formatNodeSubline({
        node_type: 'politician',
        org_category: '国会議員',
        incumbency_status: 'candidate',
        house: '衆議院',
        prefecture: '兵庫県',
      })
    ).toBe('国会議員（候補者） / 衆議院 / 兵庫県');
    expect(
      formatNodeSubline({
        node_type: 'politician',
        org_category: '首長',
        occupation: '東京都知事',
        prefecture: '東京都',
      })
    ).toBe('首長 / 東京都知事 / 東京都');
    expect(
      formatNodeSubline({ node_type: 'corp', org_category: '法人その他の団体', prefecture: '愛知県' })
    ).toBe('愛知県');
    expect(
      formatNodeSubline({ node_type: 'individual', org_category: '個人', prefecture: '東京都', occupation: '会社員' })
    ).toBe('東京都 / 会社員');
  });

  it('formats prefecture display with 総務省 mapped to 全国', () => {
    expect(formatPrefectureDisplay('総務省')).toBe('全国');
    expect(formatPrefectureDisplay('神奈川県')).toBe('神奈川県');
    expect(formatPrefectureDisplay('')).toBe('');
  });

  it('validates 13-digit corporate numbers and builds NTA Publication Site URLs', () => {
    expect(isValidCorporateNumber('7180001007771')).toBe(true);
    expect(isValidCorporateNumber('8180001007771')).toBe(false);
    expect(isValidCorporateNumber('U000000000002')).toBe(false);
    expect(isValidCorporateNumber('D000000004552')).toBe(false);

    expect(getNtaCorporateUrl('7180001007771', 'corp')).toBe(
      'https://www.houjin-bangou.nta.go.jp/henkorireki-johoto.html?selHouzinNo=7180001007771'
    );
    expect(getNtaCorporateUrl('8180001007771', 'corp')).toBeNull();
    expect(getNtaCorporateUrl('U000000000002', 'corp')).toBeNull();
    expect(getNtaCorporateUrl('D000000004552', 'organization')).toBeNull();
    expect(getNtaCorporateUrl('7180001007771', 'organization')).toBeNull();
  });

  it('determines row-level source PDF link visibility accurately', () => {
    expect(isSafeHttpUrl('https://example.com/a.pdf')).toBe(true);
    expect(isSafeHttpUrl('http://example.com/a.pdf')).toBe(true);
    expect(isSafeHttpUrl('javascript:alert(1)')).toBe(false);
    expect(isSafeHttpUrl('')).toBe(false);

    expect(hasOwnReportPdf({ has_report: 1 })).toBe(true);
    expect(hasOwnReportPdf({ has_report: 0 })).toBe(false);
    expect(hasOwnReportPdf({ has_report: undefined })).toBe(false);

    const orgWithReport = {
      has_report: 1,
      source_pdf_url: 'https://example.com/self.pdf',
      source_pdf_name: 'self.pdf',
    };
    expect(
      shouldShowRowSourcePdfLink(orgWithReport, {
        source_pdf_url: 'https://example.com/self.pdf',
        source_pdf_name: 'self.pdf',
      })
    ).toBe(false);
    expect(
      shouldShowRowSourcePdfLink(orgWithReport, {
        source_pdf_url: 'https://example.com/other.pdf',
        source_pdf_name: 'other.pdf',
      })
    ).toBe(true);
    expect(
      shouldShowRowSourcePdfLink(orgWithReport, {
        source_pdf_url: '',
        source_pdf_name: 'other.pdf',
      })
    ).toBe(false);
    expect(
      shouldShowRowSourcePdfLink(orgWithReport, {
        source_pdf_url: 'javascript:alert(1)',
        source_pdf_name: 'other.pdf',
      })
    ).toBe(false);

    const orgNameOnly = {
      has_report: 1,
      source_pdf_url: '',
      source_pdf_name: 'self.pdf',
    };
    expect(
      shouldShowRowSourcePdfLink(orgNameOnly, {
        source_pdf_url: 'https://example.com/a.pdf',
        source_pdf_name: 'self.pdf',
      })
    ).toBe(false);
    expect(
      shouldShowRowSourcePdfLink(orgNameOnly, {
        source_pdf_url: 'https://example.com/b.pdf',
        source_pdf_name: 'other.pdf',
      })
    ).toBe(true);

    const corpNode = {
      has_report: 0,
      source_pdf_url: 'https://example.com/same.pdf',
      source_pdf_name: 'same.pdf',
    };
    expect(
      shouldShowRowSourcePdfLink(corpNode, {
        source_pdf_url: 'https://example.com/same.pdf',
        source_pdf_name: 'same.pdf',
      })
    ).toBe(true);
    expect(
      shouldShowRowSourcePdfLink(corpNode, {
        source_pdf_url: '',
        source_pdf_name: 'same.pdf',
      })
    ).toBe(false);
  });

  it('resolves political org peers and counterparty PDF URLs for reconciled rows', () => {
    expect(isPoliticalOrgPeer({ node_type: 'party' })).toBe(true);
    expect(isPoliticalOrgPeer({ node_type: 'organization' })).toBe(true);
    expect(isPoliticalOrgPeer({ node_type: 'corp', org_category: '政治団体' })).toBe(true);
    expect(isPoliticalOrgPeer({ node_type: 'corp', org_category: '法人その他の団体' })).toBe(false);
    expect(isPoliticalOrgPeer({ node_type: 'individual' })).toBe(false);

    const org = { has_report: 1, source_pdf_url: 'https://example.com/self.pdf', source_pdf_name: 'self.pdf' };
    expect(
      getRowSourcePdfUrl(org, {
        source_pdf_url: 'https://example.com/self.pdf',
        source_pdf_name: 'self.pdf',
        reconcile_status: 'both_matched',
        counterparty_pdf_url: 'https://example.com/cp.pdf',
      })
    ).toBe('https://example.com/cp.pdf');
    expect(
      getRowSourcePdfUrl(org, {
        source_pdf_url: 'https://example.com/self.pdf',
        source_pdf_name: 'self.pdf',
        reconcile_status: 'self_only',
      })
    ).toBeNull();
    expect(
      getRowSourcePdfUrl(org, {
        source_pdf_url: 'https://example.com/cp.pdf',
        source_pdf_name: 'cp.pdf',
        reconcile_status: 'counterparty_only',
        counterparty_pdf_url: 'https://example.com/cp.pdf',
      })
    ).toBe('https://example.com/cp.pdf');
  });

  it('splits snapshot X-axis labels into date and Drop subline', () => {
    expect(splitSnapshotXAxisLabel('12/22 (Drop 129)')).toEqual(['12/22', 'Drop 129']);
    expect(splitSnapshotXAxisLabel('12/27 (最新)')).toEqual(['12/27', '最新']);
    expect(splitSnapshotXAxisLabel('12/25')).toEqual(['12/25', null]);
    expect(splitSnapshotXAxisLabel('12/26 Drop 187')).toEqual(['12/26', 'Drop 187']);
  });
});
