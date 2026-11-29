import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { checkBackendHealth } from './healthService';

const originalFetch = globalThis.fetch;
const originalWindow = globalThis.window;

afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalWindow) {
    globalThis.window = originalWindow;
  } else {
    Reflect.deleteProperty(globalThis, 'window');
  }
});

function installWindowTimers() {
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
    },
  });
}

test('checks health and public readiness independently', async () => {
  installWindowTimers();
  globalThis.fetch = async (input) => {
    const url = String(input);
    if (url.endsWith('/health')) {
      return new Response(JSON.stringify({ status: 'healthy', version: 'test' }), { status: 200 });
    }
    return new Response(
      JSON.stringify({
        status: 'partial',
        process_status: 'healthy',
        analysis_status: 'available',
        authentication_status: 'configured_unverified',
        protected_analysis_ready: false,
      }),
      { status: 200 }
    );
  };

  const state = await checkBackendHealth('http://localhost:8000');

  assert.equal(state.status, 'connected');
  assert.equal(state.analysisEndpointStatus, 'partial');
  assert.equal(state.endpointsConfirmed.health, true);
  assert.equal(state.endpointsConfirmed.analyze, false);
});

test('does not infer analysis readiness from a healthy backend', async () => {
  installWindowTimers();
  globalThis.fetch = async (input) => {
    if (String(input).endsWith('/health')) {
      return new Response(JSON.stringify({ status: 'healthy' }), { status: 200 });
    }
    return new Response('unavailable', { status: 503 });
  };

  const state = await checkBackendHealth('http://localhost:8000');

  assert.equal(state.status, 'connected');
  assert.equal(state.analysisEndpointStatus, 'unavailable');
  assert.equal(state.endpointsConfirmed.health, true);
  assert.equal(state.endpointsConfirmed.analyze, false);
});

test('reports readiness independently when health is unavailable', async () => {
  installWindowTimers();
  globalThis.fetch = async (input) => {
    if (String(input).endsWith('/health')) {
      return new Response(JSON.stringify({ status: 'unhealthy' }), { status: 503 });
    }
    return new Response(
      JSON.stringify({
        status: 'partial',
        process_status: 'healthy',
        analysis_status: 'available',
        authentication_status: 'configured_unverified',
        protected_analysis_ready: false,
      }),
      { status: 200 }
    );
  };

  const state = await checkBackendHealth('http://localhost:8000');

  assert.equal(state.status, 'disconnected');
  assert.equal(state.analysisEndpointStatus, 'partial');
  assert.equal(state.endpointsConfirmed.health, false);
  assert.equal(state.endpointsConfirmed.analyze, false);
});

test('does not treat an unauthorized readiness response as available', async () => {
  installWindowTimers();
  globalThis.fetch = async (input) =>
    String(input).endsWith('/health')
      ? new Response(JSON.stringify({ status: 'healthy' }), { status: 200 })
      : new Response('unauthorized', { status: 401 });

  const state = await checkBackendHealth('http://localhost:8000');

  assert.equal(state.status, 'connected');
  assert.equal(state.analysisEndpointStatus, 'unavailable');
  assert.equal(state.endpointsConfirmed.analyze, false);
});
