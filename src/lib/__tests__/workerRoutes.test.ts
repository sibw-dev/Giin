import { describe, expect, it, vi } from 'vitest';
import worker, { type Env } from '../../../worker/index';

type D1Call = { sql: string; args: unknown[] };

function makeMockEnv(handlers: {
  all?: (sql: string, args: unknown[]) => Promise<{ results: unknown[] }> | { results: unknown[] };
  first?: (sql: string, args: unknown[]) => Promise<unknown> | unknown;
  run?: (sql: string, args: unknown[]) => Promise<unknown> | unknown;
  assetsFetch?: (req: Request) => Promise<Response> | Response;
}) {
  const calls: D1Call[] = [];
  const db = {
    prepare(sql: string) {
      let boundArgs: unknown[] = [];
      const stmt = {
        bind(...args: unknown[]) {
          boundArgs = args;
          return stmt;
        },
        async all() {
          calls.push({ sql, args: boundArgs });
          if (handlers.all) return handlers.all(sql, boundArgs);
          return { results: [] };
        },
        async first() {
          calls.push({ sql, args: boundArgs });
          if (handlers.first) return handlers.first(sql, boundArgs);
          return null;
        },
        async run() {
          calls.push({ sql, args: boundArgs });
          if (handlers.run) return handlers.run(sql, boundArgs);
          return { success: true };
        },
      };
      return stmt;
    },
  } as unknown as D1Database;

  const assetsFetch = vi.fn(
    handlers.assetsFetch || (async () => new Response('STATIC_ASSET', { status: 200 }))
  );
  const env: Env = {
    DB: db,
    ASSETS: { fetch: assetsFetch } as unknown as Fetcher,
  };
  return { env, calls, assetsFetch };
}

describe('worker HTTP routes & security guards', () => {
  it('delegates non-/api/ requests to ASSETS and returns 404 for unknown /api/ routes', async () => {
    const { env, assetsFetch } = makeMockEnv({});
    const assetRes = await worker.fetch(new Request('https://fundmesh.sibw.dev/index.html'), env);
    expect(assetRes.status).toBe(200);
    expect(await assetRes.text()).toBe('STATIC_ASSET');
    expect(assetsFetch).toHaveBeenCalledTimes(1);

    const notFoundRes = await worker.fetch(new Request('https://fundmesh.sibw.dev/api/unknown'), env);
    expect(notFoundRes.status).toBe(404);
  });

  it('enforces localhost-only security gate on /api/feedback against spoofed headers and cf-ray', async () => {
    const { env, calls } = makeMockEnv({});
    const blockedRequests = [
      new Request('https://fundmesh.sibw.dev/api/feedback'),
      new Request('http://127.0.0.1:8787/api/feedback', { headers: { 'cf-ray': 'abc123-NRT' } }),
      new Request('http://127.0.0.1:8787/api/feedback', { headers: { host: 'evil.example.com' } }),
      new Request('http://127.0.0.1:8787/api/feedback', { headers: { 'x-forwarded-host': 'evil.example.com' } }),
      new Request('http://127.0.0.1:8787/api/feedback', { headers: { origin: 'https://evil.example.com' } }),
    ];

    for (const req of blockedRequests) {
      const res = await worker.fetch(req, env);
      expect(res.status).toBe(403);
      expect(res.headers.get('cache-control')).toBe('no-store');
    }
    expect(calls).toHaveLength(0);
  });

  it('handles /api/feedback GET/POST/PATCH/DELETE/405 CRUD lifecycle on localhost', async () => {
    const { env } = makeMockEnv({
      all: () => ({ results: [{ feedback_id: 1, node_id: 'D1', status: 'open' }] }),
      first: (sql, args) => {
        if (sql.includes('COUNT(*)')) return { cnt: 1 };
        if (sql.startsWith('INSERT INTO ocr_feedback')) {
          return {
            feedback_id: 10,
            fiscal_year: args[0],
            report_uid: args[1],
            node_id: args[2],
            issue_type: args[5],
          };
        }
        if (sql.startsWith('UPDATE ocr_feedback')) {
          return args[1] === 999 ? null : { feedback_id: args[1], status: args[0] };
        }
        return null;
      },
    });

    const getRes = await worker.fetch(
      new Request('http://localhost:8787/api/feedback?year=R7&node_id=D1&report_uid=42'),
      env
    );
    expect(getRes.status).toBe(200);
    expect(await getRes.json()).toEqual({
      items: [{ feedback_id: 1, node_id: 'D1', status: 'open' }],
      total_open: 1,
    });

    // POST missing node_id -> 400
    const badPost = await worker.fetch(
      new Request('http://127.0.0.1:8787/api/feedback', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ note: 'missing node_id' }),
      }),
      env
    );
    expect(badPost.status).toBe(400);

    // POST with unknown issue_type normalizes to 'other'
    const okPost = await worker.fetch(
      new Request('http://127.0.0.1:8787/api/feedback', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ node_id: 'D1', issue_type: 'bogus_type', note: 'check' }),
      }),
      env
    );
    expect(okPost.status).toBe(201);
    const postBody = (await okPost.json()) as { item: { issue_type: string; node_id: string } };
    expect(postBody.item.issue_type).toBe('other');
    expect(postBody.item.node_id).toBe('D1');

    // PATCH validation + 404 + 200
    expect(
      (
        await worker.fetch(
          new Request('http://127.0.0.1:8787/api/feedback', {
            method: 'PATCH',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ feedback_id: 10, status: 'invalid' }),
          }),
          env
        )
      ).status
    ).toBe(400);

    expect(
      (
        await worker.fetch(
          new Request('http://127.0.0.1:8787/api/feedback', {
            method: 'PATCH',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ feedback_id: 999, status: 'resolved' }),
          }),
          env
        )
      ).status
    ).toBe(404);

    expect(
      (
        await worker.fetch(
          new Request('http://127.0.0.1:8787/api/feedback', {
            method: 'PATCH',
            headers: { 'content-type': 'application/json' },
            body: JSON.stringify({ feedback_id: 10, status: 'resolved' }),
          }),
          env
        )
      ).status
    ).toBe(200);

    // DELETE validation + 200, PUT -> 405
    expect((await worker.fetch(new Request('http://127.0.0.1:8787/api/feedback', { method: 'DELETE' }), env)).status).toBe(400);
    const delRes = await worker.fetch(new Request('http://127.0.0.1:8787/api/feedback?id=10', { method: 'DELETE' }), env);
    expect(delRes.status).toBe(200);
    expect(await delRes.json()).toEqual({ deleted: 10 });
    expect((await worker.fetch(new Request('http://127.0.0.1:8787/api/feedback', { method: 'PUT' }), env)).status).toBe(405);
  });

  it('handles /api/search empty guard, 全国->総務省 mapping, limit clamping, and legacy column fallback', async () => {
    const { env, calls } = makeMockEnv({
      all: (sql) => {
        if (sql.includes('incumbency_status')) {
          throw new Error('D1_ERROR: no such column: incumbency_status');
        }
        return {
          results: [{ node_id: 'D1', node_type: 'organization', org_category: '政党', diet_member_id: '' }],
        };
      },
    });

    const emptyRes = await worker.fetch(new Request('https://fundmesh.sibw.dev/api/search?year=R7'), env);
    expect(emptyRes.status).toBe(200);
    expect(await emptyRes.json()).toEqual({ results: [] });
    expect(calls).toHaveLength(0);

    const qRes = await worker.fetch(
      new Request('https://fundmesh.sibw.dev/api/search?year=R7&q=全国&pref=全国&limit=999'),
      env
    );
    expect(qRes.status).toBe(200);
    const body = (await qRes.json()) as { results: Array<Record<string, unknown>> };
    expect(body.results).toHaveLength(1);
    expect(body.results[0].has_report).toBe(1);
    // First call tried 27-col SQL, second fell back to legacy26 SQL
    expect(calls).toHaveLength(2);
    expect(calls[1].sql).toContain("prefecture = '総務省'");
    expect(calls[1].args).toContain('総務省');
    expect(calls[1].args[calls[1].args.length - 1]).toBe(50);
  });

  it('handles /api/node/:id/neighbors bundle, leaf_bundle fallback with neg_volume, and empty miss', async () => {
    const node27 = [
      'R7', 'D1', 'organization', 'テスト会', '自民', '#D32F2F', 1, 2, 10,
      100, 50, 150, 1, '政党の支部', 0, 0, '', '東京都', '', '', '', 'a.pdf', 'https://example.com/a.pdf', 1, 1, 0, '',
    ];
    const sampleBundle = JSON.stringify([node27, [], [], 10, 20]);

    const { env, calls } = makeMockEnv({
      first: (sql, args) => {
        if (sql.includes('FROM node_bundles') && args[1] === 'D1') {
          return { bundle_json: sampleBundle };
        }
        if (sql.includes('neg_volume = ?') && args[2] === 'P_LEAF' && args[1] === -150) {
          return { leaf_bundle_json: sampleBundle };
        }
        return null;
      },
    });

    const hitRes = await worker.fetch(new Request('https://fundmesh.sibw.dev/api/node/D1/neighbors?year=R7'), env);
    expect(hitRes.status).toBe(200);
    const hitBody = (await hitRes.json()) as { node: { node_id: string }; other_income_amount: number };
    expect(hitBody.node.node_id).toBe('D1');
    expect(hitBody.other_income_amount).toBe(10);

    const leafRes = await worker.fetch(
      new Request('https://fundmesh.sibw.dev/api/node/P_LEAF/neighbors?year=R7&vol=150'),
      env
    );
    expect(leafRes.status).toBe(200);
    const leafBody = (await leafRes.json()) as { node: { node_id: string }; other_expense_amount: number };
    expect(leafBody.node.node_id).toBe('D1');
    expect(leafBody.other_expense_amount).toBe(20);
    expect(calls.some((c) => c.sql.includes('neg_volume = ?') && c.args[1] === -150)).toBe(true);

    const missRes = await worker.fetch(new Request('https://fundmesh.sibw.dev/api/node/MISSING/neighbors?year=R7'), env);
    expect(missRes.status).toBe(200);
    expect(await missRes.json()).toEqual({
      node: null,
      neighbors: [],
      edges: [],
      other_income_amount: 0,
      other_expense_amount: 0,
      breakdown: null,
    });
  });

  it('handles /api/meta and falls back when is_party_hq column is missing', async () => {
    const { env } = makeMockEnv({
      all: (sql) => {
        if (sql.includes('FROM meta_years')) {
          return { results: [{ fiscal_year: 'R7', label: '令和7年' }] };
        }
        if (sql.includes('is_party_hq')) {
          throw new Error('D1_ERROR: no such column: is_party_hq');
        }
        return { results: [{ party_name: '自民', color: '#D32F2F', node_count: 10, volume: 1000 }] };
      },
    });

    const res = await worker.fetch(new Request('https://fundmesh.sibw.dev/api/meta'), env);
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({
      years: [{ fiscal_year: 'R7', label: '令和7年' }],
      parties: [{ party_name: '自民', color: '#D32F2F', node_count: 10, volume: 1000 }],
    });
  });
});
