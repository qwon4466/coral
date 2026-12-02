/** Keep old bookmarks usable while Coral is the only active application. */
export default {
  fetch(request) {
    if (request.method !== 'GET' && request.method !== 'HEAD') {
      return new Response('Coral 주소를 사용해 주세요.', { status: 405, headers: { 'Cache-Control': 'no-store' } })
    }
    const destination = new URL(request.url)
    destination.host = 'coral.hkl9292.workers.dev'
    return new Response(null, {
      status: 302,
      headers: { Location: destination.toString(), 'Cache-Control': 'no-store' },
    })
  },
}
