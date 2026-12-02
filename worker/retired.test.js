import assert from 'node:assert/strict'
import test from 'node:test'
import retired from './retired.js'

test('old address redirects read requests to Coral and rejects mutations', () => {
  const redirect = retired.fetch(new Request('https://archive-atlas-app.hkl9292.workers.dev/path?q=reef'))
  assert.equal(redirect.status, 302)
  assert.equal(redirect.headers.get('Location'), 'https://coral.hkl9292.workers.dev/path?q=reef')
  const mutation = retired.fetch(new Request('https://archive-atlas-app.hkl9292.workers.dev/api/text', { method: 'POST' }))
  assert.equal(mutation.status, 405)
})
