import assert from 'node:assert/strict';
import test from 'node:test';
import worker from './index.js';

function setup() {
  let forwarded;
  const env = {
    ARCHIVE_PROXY_SECRET: 'private-test-secret',
    ARCHIVE_ORIGIN: { fetch: async request => {
      forwarded = request;
      return new Response('ok', { status: 200 });
    } },
  };
  return { env, get forwarded() { return forwarded; } };
}

test('opens the page and API without a login challenge', async () => {
  const state = setup();
  for (const path of ['/', '/api/health', '/api/backup']) {
    const response = await worker.fetch(new Request(`https://coral.example.workers.dev${path}`), state.env);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('WWW-Authenticate'), null);
  }
});

test('forwards the path and private secret without browser credentials', async () => {
  const state = setup();
  const request = new Request('https://archive.example.workers.dev/api/search?q=brand', {
    headers: { Cookie: 'private-session=secret', Authorization: 'Basic ' + btoa('hkl9292:passphrase-123'), 'X-Archive-Proxy-Secret': 'forged' },
  });
  const response = await worker.fetch(request, state.env, {});
  assert.equal(response.status, 200);
  assert.equal(state.forwarded.url, 'http://localhost:8765/api/search?q=brand');
  assert.equal(state.forwarded.headers.get('X-Archive-Proxy-Secret'), 'private-test-secret');
  assert.equal(state.forwarded.headers.get('Cookie'), null);
  assert.equal(state.forwarded.headers.get('Authorization'), null);
});

test('requires Worker Access and passes its signed assertion to the origin', async () => {
  const state = setup();
  state.env.ARCHIVE_REQUIRE_CF_ACCESS = '1';
  const request = new Request('https://coral.example.workers.dev/api/mail/status', {
    headers: { 'Cf-Access-Jwt-Assertion': 'signed-access-assertion' },
  });
  assert.equal((await worker.fetch(request, state.env, {})).status, 403);
  assert.equal(state.forwarded, undefined);
  assert.equal((await worker.fetch(request, state.env, { access: { aud: 'app-audience' } })).status, 200);
  assert.equal(state.forwarded.headers.get('Cf-Access-Jwt-Assertion'), 'signed-access-assertion');
});

test('allows public mutations from the same origin', async () => {
  const state = setup();
  const request = new Request('https://coral.example.workers.dev/api/text', {
    method: 'POST', headers: { Origin: 'https://coral.example.workers.dev' }, body: '{}',
  });
  assert.equal((await worker.fetch(request, state.env)).status, 200);
  assert.equal(state.forwarded.method, 'POST');
});

test('keeps the private service host even for a double-slash path', async () => {
  const state = setup();
  const request = new Request('https://archive.example.workers.dev//other.example/path');
  assert.equal((await worker.fetch(request, state.env, {})).status, 200);
  assert.equal(new URL(state.forwarded.url).host, 'localhost:8765');
});

test('rejects cross-site mutations and missing origin configuration', async () => {
  const state = setup();
  const request = new Request('https://archive.example.workers.dev/api/text', {
    method: 'POST', headers: { Origin: 'https://other.example' }, body: '{}',
  });
  assert.equal((await worker.fetch(request, state.env)).status, 403);
  assert.equal(state.forwarded, undefined);
  assert.equal((await worker.fetch(new Request('https://archive.example.workers.dev/'), {}, {})).status, 503);
});
