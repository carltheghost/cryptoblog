import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = readFileSync(new URL('../src/lib/api.ts', import.meta.url), 'utf8');
const javascript = ts.transpileModule(source, { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
} }).outputText;

function client(response) {
  const calls = [];
  const exports = {};
  vm.runInNewContext(javascript, { exports, FormData, process: { env: { NEXT_PUBLIC_API_URL: 'http://fixture.local' } },
    fetch: async (url, options) => { calls.push({ url, options }); return response(); },
  }, { filename: 'src/lib/api.ts' });
  return { ...exports, calls };
}

test('successful non-JSON replies cannot masquerade as completed API actions', async () => {
  const { api } = client(() => new Response('<html>not an API response</html>'));
  await assert.rejects(api.wallet.executeBatch(), { name: 'ApiError', status: 502, message: /invalid JSON/ });
});

test('structured validation errors identify the invalid field in the user-facing message', async () => {
  const { api } = client(() => new Response(JSON.stringify({ detail: [
    { loc: ['body', 'amount'], msg: 'Input should be greater than 0', type: 'greater_than' },
  ] }), { status: 422 }));
  await assert.rejects(api.cefi.fiatDeposit({ amount: -1 }), {
    name: 'ApiError', status: 422, message: 'body.amount: Input should be greater than 0',
  });
});

test('trading pair segments use the same encoded route for book and chart', async () => {
  const { api, calls } = client(() => new Response('{}'));
  await api.cefi.orderbook('BTC/USDT');
  await api.cefi.chart('BTC/USDT');
  assert.deepEqual(calls.map((call) => call.url), [
    'http://fixture.local/api/cefi/orderbook/BTC%2FUSDT',
    'http://fixture.local/api/cefi/chart/BTC%2FUSDT',
  ]);
});

test('uploads require an actual retrievable local image receipt and retain API error details', async () => {
  const image = new File(['fixture'], 'pixel.png', { type: 'image/png' });
  const malformed = client(() => new Response(JSON.stringify({ cid: 'ipfs://invented', status: 'pinned' })));
  await assert.rejects(malformed.api.storage.upload(image), { status: 502, message: /retrievable local image/ });
  const rejected = client(() => new Response(JSON.stringify({ detail: 'Images must be 5 MiB or smaller' }), { status: 413 }));
  await assert.rejects(rejected.api.storage.upload(image), { status: 413, message: 'Images must be 5 MiB or smaller' });
  const good = client(() => new Response(JSON.stringify({ url: 'http://fixture.local/image.png', storage: 'local', size: 7 })));
  assert.equal((await good.api.storage.upload(image)).url, 'http://fixture.local/image.png');
  assert.equal(good.calls[0].options.body.get('file').name, 'pixel.png');
});
