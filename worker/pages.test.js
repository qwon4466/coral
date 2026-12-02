import assert from 'node:assert/strict';
import test from 'node:test';
import pages from '../pages-proxy/_worker.js';

test('fails closed before the Worker binding is configured', async () => {
  const response = await pages.fetch(new Request('https://little-wings-3aq.pages.dev/'), {});
  assert.equal(response.status, 503);
});

test('passes the exact request and response to the bound Worker', async () => {
  let received;
  const request = new Request('https://little-wings-3aq.pages.dev/api/search?q=brand', {
    headers: { Authorization: 'Basic example' },
  });
  const response = await pages.fetch(request, {
    ARCHIVE_GATEWAY: { fetch: async value => {
      received = value;
      return new Response('ok', { status: 200 });
    } },
  });
  assert.equal(received, request);
  assert.equal(response.status, 200);
});
