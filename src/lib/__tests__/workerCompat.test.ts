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
  });
});
