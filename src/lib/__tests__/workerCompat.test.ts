import { describe, expect, it } from 'vitest';
import { unpackBundleJson } from '../../../worker/index';

describe('worker bundle backward compatibility', () => {
  it('decodes legacy 21-column D1 node tuple without shifting PDF URL', () => {
    const legacyNode = [
      'R7',
      'D000000028448',
      'organization',
      '神田やすたかと丸亀元気会',
      '',
      '#64748B',
      2083.82,
      -8771.32,
      25.02,
      55000,
      55000,
      110000,
      1,
      'その他の政治団体',
      '香川県',
      '',
      '',
      '',
      '3-175.pdf',
      'https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf',
      13818,
    ];
    expect(legacyNode).toHaveLength(21);

    const decoded = unpackBundleJson(JSON.stringify([legacyNode, [legacyNode], [], 0, 0]));
    expect(decoded.node).not.toBeNull();
    expect(decoded.node?.prefecture).toBe('香川県');
    expect(decoded.node?.source_pdf_name).toBe('3-175.pdf');
    expect(decoded.node?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
    expect(decoded.node?.report_uid).toBe(13818);
    expect(decoded.node?.is_fund_management_org).toBe(0);
    expect(decoded.node?.is_diet_member_related_org).toBe(0);
    expect(decoded.node?.law_clause).toBe('');

    expect(decoded.neighbors[0]?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
  });

  it('decodes current 24-column D1 node tuple accurately', () => {
    const currentNode = [
      'R7',
      'D000000028448',
      'organization',
      '神田やすたかと丸亀元気会',
      '',
      '#64748B',
      -1779.61,
      -8560.65,
      25.02,
      55000,
      55000,
      110000,
      1,
      'その他の政治団体',
      1,
      1,
      '1号',
      '香川県',
      '',
      '',
      '',
      '3-175.pdf',
      'https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf',
      13818,
    ];
    expect(currentNode).toHaveLength(24);

    const decoded = unpackBundleJson(JSON.stringify([currentNode, [], [], 0, 0]));
    expect(decoded.node?.is_fund_management_org).toBe(1);
    expect(decoded.node?.is_diet_member_related_org).toBe(1);
    expect(decoded.node?.law_clause).toBe('1号');
    expect(decoded.node?.prefecture).toBe('香川県');
    expect(decoded.node?.source_pdf_name).toBe('3-175.pdf');
    expect(decoded.node?.source_pdf_url).toBe('https://www.pref.kagawa.lg.jp/documents/64832/3-175.pdf');
    expect(decoded.node?.report_uid).toBe(13818);
    expect(decoded.node?.has_report).toBe(1);
    expect(decoded.node?.is_party_hq).toBe(0);
  });

  it('normalizes legacy 24-column corp/political_org tuple to organization with has_report=0', () => {
    const legacyPolCorp = [
      'R7',
      'D000000029559',
      'corp',
      '公明党熊本県本部',
      '公明',
      '#F59E0B',
      100,
      200,
      12,
      500000,
      0,
      500000,
      2,
      '政治団体',
      0,
      0,
      '',
      '熊本県',
      '',
      '',
      '',
      'src.pdf',
      'https://example.com/src.pdf',
      0,
    ];
    expect(legacyPolCorp).toHaveLength(24);
    const decoded = unpackBundleJson(JSON.stringify([legacyPolCorp, [], [], 0, 0]));
    expect(decoded.node?.node_type).toBe('organization');
    expect(decoded.node?.org_category).toBe('政治団体');
    expect(decoded.node?.has_report).toBe(0);
    expect(decoded.node?.is_party_hq).toBe(0);
  });

  it('decodes 26-column legacy tuple and infers incumbency_status for Diet members', () => {
    const node26 = [
      'R7',
      'M000000000001',
      'politician',
      '高市 早苗',
      '自民',
      '#E11D48',
      10,
      20,
      16,
      1000000,
      500000,
      1500000,
      1,
      '国会議員',
      0,
      0,
      '',
      '奈良県',
      '',
      '001',
      '衆議院',
      '',
      '',
      0,
      0,
      0,
    ];
    expect(node26).toHaveLength(26);
    const decoded = unpackBundleJson(JSON.stringify([node26, [], [], 0, 0]));
    expect(decoded.node?.incumbency_status).toBe('incumbent');
    expect(decoded.node?.org_category).toBe('国会議員');
  });

  it('decodes current 27-column D1 node tuple with incumbency_status accurately', () => {
    const node27 = [
      'R7',
      'M000000000999',
      'politician',
      '相川 絹二郎',
      '',
      '#64748B',
      120,
      340,
      14,
      1000000,
      0,
      1000000,
      2,
      '首長',
      0,
      0,
      '',
      '東京都',
      '東京都知事',
      '',
      '',
      '',
      '',
      0,
      0,
      0,
      'unknown',
    ];
    expect(node27).toHaveLength(27);
    const decoded = unpackBundleJson(JSON.stringify([node27, [], [], 0, 0]));
    expect(decoded.node?.node_type).toBe('politician');
    expect(decoded.node?.org_category).toBe('首長');
    expect(decoded.node?.occupation).toBe('東京都知事');
    expect(decoded.node?.incumbency_status).toBe('unknown');
  });
});
