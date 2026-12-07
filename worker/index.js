/** Private Workers VPC gateway for the local Coral server. */

const MAX_UPLOAD_BYTES = 90 * 1024 * 1024;

export default {
  async fetch(request, env, ctx) {
    if (!env.ARCHIVE_ORIGIN || !env.ARCHIVE_PROXY_SECRET) {
      return new Response('서버 연결 설정이 없습니다.', { status: 503 });
    }
    if (env.ARCHIVE_REQUIRE_CF_ACCESS === '1' && !ctx?.access) {
      return new Response('Cloudflare Access 인증이 필요합니다.', { status: 403 });
    }

    const url = new URL(request.url);
    if (['POST', 'PATCH', 'DELETE'].includes(request.method)) {
      const origin = request.headers.get('Origin');
      if (origin && origin !== url.origin) {
        return new Response('요청 출처가 일치하지 않습니다.', { status: 403 });
      }
    }
    const length = Number(request.headers.get('Content-Length') || 0);
    if (length > MAX_UPLOAD_BYTES) return new Response('파일 크기 제한을 넘었습니다.', { status: 413 });

    const target = new URL('http://localhost:8765');
    target.pathname = url.pathname;
    target.search = url.search;
    const headers = new Headers(request.headers);
    headers.delete('Host');
    headers.delete('Cf-Access-Jwt-Assertion');
    // The origin independently verifies the token signature, audience and expiry.
    const accessJwt = request.headers.get('Cf-Access-Jwt-Assertion');
    if (accessJwt) headers.set('Cf-Access-Jwt-Assertion', accessJwt);
    headers.delete('Cookie');
    headers.delete('Authorization');
    headers.delete('X-Archive-Proxy-Secret');
    headers.set('X-Archive-Proxy-Secret', env.ARCHIVE_PROXY_SECRET);

    const proxied = new Request(target, {
      method: request.method,
      headers,
      body: ['GET', 'HEAD'].includes(request.method) ? undefined : request.body,
      redirect: 'manual',
      duplex: 'half',
    });
    try {
      return await env.ARCHIVE_ORIGIN.fetch(proxied);
    } catch {
      return new Response('내 컴퓨터의 아카이브 서버에 연결할 수 없습니다.', { status: 502 });
    }
  },
};
