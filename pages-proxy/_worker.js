/** Keeps the existing Pages URL while the private Worker reaches the PC. */
export default {
  async fetch(request, env) {
    if (!env.ARCHIVE_GATEWAY) {
      return new Response('아카이브 연결이 설정되지 않았습니다.', { status: 503 });
    }
    try {
      return await env.ARCHIVE_GATEWAY.fetch(request);
    } catch {
      return new Response('아카이브 게이트웨이에 연결할 수 없습니다.', { status: 502 });
    }
  },
};
