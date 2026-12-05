import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

function loadComponent(relative, extraModules = {}, extraGlobals = {}, ref = {}) {
  const effects = [];
  const code = ts.transpileModule(readFileSync(new URL(relative, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const modules = {
    react: { useEffect: (effect) => effects.push(effect), useRef: () => ({ current: ref }),
      useState: (initial) => [initial, () => {}], useCallback: (callback) => callback },
    'react/jsx-runtime': { jsx: () => null, jsxs: () => null },
    '@tanstack/react-query': { useQueryClient: () => ({ invalidateQueries() {} }) },
    '@/components/ui/glass-panel': { GlassPanel() {} }, '@/lib/utils': { cn() {} },
    '@/hooks/use-toast-action': { toastAction() {} }, ...extraModules,
  };
  const exports = {};
  vm.runInNewContext(code, { exports, process: { env: {} }, require: (name) => {
    assert.ok(name in modules, `Unexpected dependency: ${name}`); return modules[name];
  }, ...extraGlobals });
  return { exports, mount: () => effects[0]() };
}

test('leaving the trading owner cancels reconnects and ignores its delayed chart reply', async () => {
  const sockets = [];
  const timers = new Map();
  let resolveChart;
  const chartReply = new Promise((resolve) => { resolveChart = resolve; });
  let chartRemoved = false;
  let painted = 0;
  const component = loadComponent('../src/components/cefi/spot-trading.tsx', {
    '@/lib/api': { api: { cefi: { chart: () => chartReply, ticker: async () => ({ pairs: [] }) } }, queryKeys: {} },
    'lightweight-charts': { ColorType: { Solid: 'solid' }, CandlestickSeries: {}, createChart: () => ({
      addSeries: () => ({ setData() { assert.equal(chartRemoved, false); painted++; } }),
      applyOptions() {}, remove() { chartRemoved = true; },
    }) },
  }, {
    WebSocket: class { constructor() { sockets.push(this); } close() {} },
    ResizeObserver: class { observe() {} disconnect() {} },
    setTimeout: (callback) => { const key = {}; timers.set(key, callback); return key; },
    clearTimeout: (key) => timers.delete(key),
  }, { clientWidth: 300 });
  component.exports.SpotTrading();
  const dispose = component.mount();
  const lateClose = sockets[0].onclose;
  dispose();
  lateClose();
  resolveChart({ candles: [{ open: 1, high: 2, low: 1, close: 2 }] });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(timers.size, 0, 'Disposed owners must not reconnect');
  assert.equal(chartRemoved, true);
  assert.equal(painted, 0, 'A late REST reply cannot repaint a disposed chart');
});

test('the existing chart owner supplies an Intl-safe locale without discarding valid preferences', () => {
  for (const [language, expected] of [['en-US@posix', 'en-US'], ['de-DE', 'de-DE'], ['pt-br', 'pt-BR'], ['', 'en-US']]) {
    let supplied;
    const component = loadComponent('../src/components/cefi/spot-trading.tsx', {
      '@/lib/api': { api: { cefi: { chart: async () => ({ candles: [] }), ticker: async () => ({ pairs: [] }) } }, queryKeys: {} },
      'lightweight-charts': { ColorType: { Solid: 'solid' }, CandlestickSeries: {}, createChart: (_owner, options) => {
        supplied = options.localization?.locale;
        // The real chart library passes this language to Date#toLocaleString.
        // Execute that Intl boundary so the observed POSIX error is reproduced.
        new Date('2026-12-05T12:00:00Z').toLocaleString(supplied ?? language, { month: 'short' });
        return { addSeries: () => ({ setData() {} }), applyOptions() {}, remove() {} };
      } },
    }, {
      navigator: { language },
      WebSocket: class { close() {} },
      ResizeObserver: class { observe() {} disconnect() {} },
      setTimeout, clearTimeout,
    }, { clientWidth: 300 });
    component.exports.SpotTrading();
    const dispose = component.mount();
    assert.equal(supplied, expected);
    dispose();
  }
});

test('an order-book close starts one fallback, and late socket events cannot restart it after unmount', () => {
  const sockets = [];
  const timers = new Map();
  const component = loadComponent('../src/components/cefi/order-book.tsx', {
    '@/lib/api': { api: { cefi: { orderbook: async () => ({ bids: [], asks: [], last_price: 1 }) } } },
  }, {
    WebSocket: class { constructor() { sockets.push(this); } close() {} },
    setInterval: (callback) => { const key = {}; timers.set(key, callback); return key; },
    clearInterval: (key) => timers.delete(key),
  });
  component.exports.OrderBook({});
  const dispose = component.mount();
  const lateError = sockets[0].onerror;
  sockets[0].onclose();
  lateError();
  assert.equal(timers.size, 1);
  dispose();
  lateError();
  assert.equal(timers.size, 0);
});

test('the existing tesseract canvas freezes for reduced motion and resumes only while visible', () => {
  const scheduled = new Map();
  const listeners = new Map();
  let frames = 0;
  const context = new Proxy({}, { get: (_object, key) => key === 'clearRect' ? () => { frames++; } : () => {}, set: () => true });
  const motion = { matches: true, addEventListener: (_name, callback) => listeners.set('motion', callback),
    removeEventListener: () => listeners.delete('motion') };
  const document = { hidden: false, addEventListener: (_name, callback) => listeners.set('visibility', callback),
    removeEventListener: () => listeners.delete('visibility') };
  const component = loadComponent('../src/components/omniverse/tesseract-field.tsx', {
    '@/store/omniverse': { useOmniverseStore: () => ({ dimension: 4, overdrive: false }) },
  }, {
    window: { innerWidth: 390, innerHeight: 844, matchMedia: () => motion, addEventListener() {}, removeEventListener() {} },
    document, requestAnimationFrame: (callback) => { const key = {}; scheduled.set(key, callback); return key; },
    cancelAnimationFrame: (key) => scheduled.delete(key),
  }, { getContext: () => context });
  component.exports.TesseractField();
  const dispose = component.mount();
  assert.equal(frames, 1);
  assert.equal(scheduled.size, 0);
  motion.matches = false; listeners.get('motion')();
  assert.equal(scheduled.size, 1);
  document.hidden = true; listeners.get('visibility')();
  assert.equal(scheduled.size, 0);
  document.hidden = false; listeners.get('visibility')();
  assert.equal(scheduled.size, 1);
  dispose();
  assert.equal(scheduled.size, 0);
  assert.equal(listeners.size, 0);
});
